import hashlib
from decimal import Decimal
from typing import BinaryIO

def rubles_to_kopecks(amount: Decimal | str | int) -> int:
    value = Decimal(str(amount))
    if not value.is_finite():
        raise ValueError("Некорректная денежная сумма")
    kopecks = value * 100
    if kopecks != kopecks.to_integral_value():
        raise ValueError("Сумма содержит доли копейки")
    return int(kopecks)

def kopecks_to_rubles(amount: int) -> Decimal:
    return Decimal(amount) / Decimal(100)

def calculate_file_hash(file: BinaryIO) -> str:
    position = file.tell()
    sha256 = hashlib.sha256()
    try:
        file.seek(0)
        while chunk := file.read(65536):
            sha256.update(chunk)
        return sha256.hexdigest()
    finally:
        file.seek(position)