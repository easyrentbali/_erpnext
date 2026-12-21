"""Disable automatic outbound email in this isolated trial, preserving cron."""
import json
from pathlib import Path

assert env.cr.dbname == 'accounting_trial'
assert env['res.company'].browse(1).name == 'Zahir Trial - PT EASY RENT BALI MOBILINDO'
targets = env['ir.cron'].search([]).filtered(lambda cron: any(value in cron.name.lower() for value in [
    'digest email', 'follow-up', 'email queue', 'scheduled messages', 'snailmail']))
targets.write({'active': False})
assert not env['ir.mail_server'].search_count([]), 'Unexpected outgoing server; preserve and review'
assert not targets.filtered('active')
# Installing the Community suite must not opt the trial into external rate
# services. Historical rates stay as imported; updates require explicit use.
rate_cron = env.ref('om_currency_rate_update.ir_cron_update_currency_rates', raise_if_not_found=False)
if rate_cron:
    rate_cron.write({'active': False})
    env['res.company'].search([]).write({'rate_interval': 'manual'})
    assert not rate_cron.active
env.cr.commit()
receipt = {'outgoing_servers': 0, 'automatic_email_crons_disabled': len(targets), 'live_delivery_enabled': False,
           'automatic_external_currency_updates': False}
path = Path('/var/lib/odoo/.accounting-inputs/outbound-email-guard.json')
path.write_text(json.dumps(receipt) + '\n')
path.chmod(0o600)
print(json.dumps(receipt))
