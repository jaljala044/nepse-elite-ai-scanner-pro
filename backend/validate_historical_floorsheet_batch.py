import csv
import hashlib
import io
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from decimal import Decimal
from pathlib import Path

HEADER = 'date transaction_no symbol buyer seller quantity rate amount'.split()
FIELDS = ('date sha256 byte_count rows valid_contracts quantity turnover_npr '
          'exact_duplicates conflicting_ids wrong_session invalid_rows amount_mismatches '
          'broker_pair_numeric activity complete_session').split()
RATE = re.compile(r'\d+(?:\.\d+)?\Z')
ID = re.compile(r'(?:[0-9]{1,4}|[0-9]{12,22})\Z')
BROKER = re.compile(r'[1-9][0-9]*\Z')


def validate(job):
    date, filename = job
    raw = Path(filename).read_bytes()
    reader = csv.reader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
    prefix = date.replace('-', '')
    header = next(reader, None)
    alternative = header == 'transaction symbol buyer seller quantity rate amount date'.split()
    if header != HEADER and not alternative:
        return dict(zip(FIELDS, [date, hashlib.sha256(raw).hexdigest(), len(raw), '', 0, 0, 0,
                                 '', '', '', '', '', '', 'INVALID_HEADER', 'UNESTABLISHED']))
    seen, conflicts = {}, set()
    rows = dup = wrong = invalid = amounts = 0
    for row in reader:
        rows += 1
        if len(row) != 8:
            invalid += 1
            continue
        if alternative:
            contract, symbol, buyer, seller, qty, rate, amount, trade_date = row
            if re.fullmatch(r'[0-9]+[.]0+', qty):
                qty = qty.split('.')[0]
        else:
            trade_date, contract, symbol, buyer, seller, qty, rate, amount = row
        contract_date_mismatch = len(contract) >= 12 and not contract.startswith(prefix)
        if trade_date != date or contract_date_mismatch:
            wrong += 1
            if ID.fullmatch(contract) and contract.startswith(prefix):
                conflicts.add(contract)
            continue
        if not ID.fullmatch(contract) or not symbol.strip() or not qty.isascii() or not qty.isdecimal() or not RATE.fullmatch(rate):
            invalid += 1
            if ID.fullmatch(contract):
                conflicts.add(contract)
            continue
        quantity, price = int(qty), Decimal(rate)
        if quantity <= 0 or price <= 0:
            invalid += 1
            conflicts.add(contract)
            continue
        value = quantity * price
        if not RATE.fullmatch(amount) or abs(value - Decimal(amount)) > Decimal('0.01'):
            amounts += 1
        signature = (symbol, buyer, seller, quantity, price, Decimal(amount) if RATE.fullmatch(amount) else amount)
        previous = seen.setdefault(contract, signature)
        if previous is not signature:
            if previous == signature:
                dup += 1
            else:
                conflicts.add(contract)
    quantity = broker = valid = 0
    turnover = Decimal(0)
    for contract, (_, buyer, seller, qty, rate, _) in seen.items():
        if contract in conflicts:
            continue
        quantity += qty
        turnover += qty * rate
        valid += 1
        broker += bool(BROKER.fullmatch(buyer) and BROKER.fullmatch(seller))
    activity = 'POSITIVE_CONTRACTS' if valid else 'NO_QUALIFYING_CONTRACT'
    return dict(zip(FIELDS, [date, hashlib.sha256(raw).hexdigest(), len(raw), rows, valid, quantity, str(turnover),
                             dup, len(conflicts), wrong, invalid, amounts, broker, activity, 'UNESTABLISHED']))


def safe_validate(job):
    try:
        return validate(job)
    except (csv.Error, UnicodeError, OSError, ValueError) as error:
        date, filename = job
        path = Path(filename)
        raw = b''
        try:
            if path.is_file():
                raw = path.read_bytes()
        except OSError:
            # Preserve the original validation failure even when the source
            # cannot be reopened to calculate a fallback digest.
            pass
        return dict(date=date, sha256=hashlib.sha256(raw).hexdigest() if raw else '',
                    byte_count=len(raw), activity=f'ERROR_{type(error).__name__}', complete_session='UNESTABLISHED')


if __name__ == '__main__':
    root, inventory, output = map(Path, sys.argv[1:])
    with inventory.open() as source:
        jobs = [(r['date'], root / r['archive_path']) for r in csv.DictReader(source) if r['archive_path']]
    with ProcessPoolExecutor(max_workers=min(12,len(os.sched_getaffinity(0)))) as pool:
        with output.open('w', newline='', buffering=1) as stream:
            writer = csv.DictWriter(stream, FIELDS)
            writer.writeheader()
            for result in pool.map(safe_validate, jobs, chunksize=3):
                writer.writerow(result)
