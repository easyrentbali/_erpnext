const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const sourcePath = path.resolve(__dirname, '../erpnext-app/easyrent_multicompany/public/js/desk_usability.js');

function setup() {
  const document = new EventTarget();
  let sections = [];
  document.body = {};
  document.querySelectorAll = () => sections;
  class Link {
    constructor() { this.df = {}; this.searches = []; this.options = 'Company'; }
    make_input() {
      this.input = new EventTarget();
      Object.assign(this.input, {dataset: {}, value: 'Company A'});
      this.input.attributes = {};
      this.input.hasAttribute = key => key in this.input.attributes;
      this.input.setAttribute = (key, value) => { this.input.attributes[key] = value; };
      this.awesomplete = {get_item: key => this.items?.[key]};
      return 'native-result';
    }
    get_options() { return this.options; }
    on_input(event) { this.searches.push(event.target.value); }
    get_translated(value) { return value; }
    set_input_value(value) { this.input.value = value; }
  }
  const callbacks = [];
  const frappe = {ui: {form: {ControlLink: Link}}, after_ajax: fn => fn()};
  const window = {frappe};
  const navigator = {userActivation: {isActive: true}};
  const context = {window, frappe, document, navigator, queueMicrotask: fn => fn(),
    requestAnimationFrame: fn => fn(), MutationObserver: class {constructor(fn) { callbacks.push(fn); } observe() {}},
    $: () => ({on() {}}), __: value => value};
  vm.runInNewContext(fs.readFileSync(sourcePath, 'utf8'), context, {filename: sourcePath});
  const control = new Link();
  assert.equal(control.make_input(), 'native-result');
  const fire = (target, name, props = {}) => {
    const event = new Event(name);
    for (const [key, value] of Object.entries(props)) Object.defineProperty(event, key, {value});
    target.dispatchEvent(event);
  };
  return {control, document, window, navigator, callbacks, fire, setSections: value => { sections = value; }};
}

test('populated focus browses through native query without changing the value', () => {
  const {control, fire, window} = setup();
  window.easyrentDeskUsability.attachLink(control); // Must not double-bind.
  fire(control.input, 'focus');
  assert.deepEqual(control.searches, ['']);
  assert.equal(control.input.value, 'Company A');
  fire(control.input, 'blur');
});

test('Link fields receive their translated native label without replacing existing accessibility metadata', () => {
  const {window} = setup();
  const Link = window.frappe.ui.form.ControlLink;
  const labeled = new Link(); labeled.df.label = 'Customer'; labeled.make_input();
  assert.equal(labeled.input.attributes['aria-label'], 'Customer');
});

test('empty, dependent, readonly and disabled controls retain native behavior', () => {
  for (const change of [c => {c.input.value = '';}, c => {c.options = '';},
      c => {c.input.disabled = true;}, c => {c.input.readOnly = true;}, c => {c.df.read_only = 1;}]) {
    const {control, fire} = setup();
    change(control); fire(control.input, 'focus');
    assert.deepEqual(control.searches, []);
  }
});

test('explicit Enter accepts highlighted result; Tab, typing and action options stay native', () => {
  for (const keyCode of [9, 13]) {
    const {control, fire} = setup();
    control.items = {b: {value: 'Company B'}};
    fire(control.input, 'focus');
    fire(control.input, 'awesomplete-select', {originalEvent: {keyCode}, text: {value: 'b'}});
    assert.equal(control.input.value, keyCode === 13 ? 'Company B' : 'Company A');
  }
  for (const clear of ['input', 'blur']) {
    const {control, fire} = setup();
    control.items = {b: {label: 'B', value: 'Company B'}};
    fire(control.input, 'focus'); fire(control.input, clear);
    fire(control.input, 'awesomplete-select', {originalEvent: {keyCode: 13}, text: {value: 'b'}});
    assert.equal(control.input.value, 'Company A');
  }
  const {control, fire} = setup();
  control.items = {new: {action() {}}}; fire(control.input, 'focus');
  for (const value of ['new', 'missing']) fire(control.input, 'awesomplete-select', {originalEvent: {keyCode: 13}, text: {value}});
  assert.equal(control.input.value, 'Company A');
});

test('native Select picker requires user activation and safely falls back', () => {
  const {document, navigator, fire} = setup();
  let calls = 0;
  const target = {matches: () => true, showPicker() { calls++; }};
  fire(document, 'focusin', {target}); assert.equal(calls, 1);
  fire(document, 'pointerdown');
  fire(document, 'focusin', {target}); assert.equal(calls, 1);
  fire(document, 'keydown');
  fire(document, 'focusin', {target}); assert.equal(calls, 2);
  navigator.userActivation.isActive = false;
  fire(document, 'focusin', {target}); assert.equal(calls, 2);
  navigator.userActivation.isActive = true; target.showPicker = () => { throw Error('Unsupported context'); };
  assert.doesNotThrow(() => fire(document, 'focusin', {target}));
});

test('sidebar groups expose their native label, controlled region and changing expanded state', () => {
  const {window, callbacks, document, fire, setSections} = setup();
  const attrs = {};
  const button = {setAttribute: (key, value) => { attrs[key] = value; }};
  let hidden = true;
  const children = {id: '', classList: {contains: () => hidden}};
  const section = {querySelector: selector => selector.includes('drop-icon') ? button :
    selector.includes('nested-container') ? children : {textContent: ' Reports '}};
  setSections([section]); window.easyrentDeskUsability.syncSidebar();
  assert.equal(attrs['aria-label'], 'Reports'); assert.equal(attrs['aria-expanded'], 'false');
  assert.equal(attrs['aria-controls'], children.id);
  hidden = false;
  fire(document, 'click', {target: {closest: () => true}});
  assert.equal(attrs['aria-expanded'], 'true');
  callbacks[0]();
  setSections([{querySelector: () => null}]); window.easyrentDeskUsability.syncSidebar();
});
