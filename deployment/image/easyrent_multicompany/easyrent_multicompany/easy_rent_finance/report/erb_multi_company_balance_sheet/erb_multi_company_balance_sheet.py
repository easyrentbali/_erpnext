from easyrent_multicompany.reports import execute as run

def execute(filters=None):
    return run('Balance Sheet', filters)
