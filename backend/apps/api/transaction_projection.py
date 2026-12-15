from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, NamedTuple
from uuid import UUID

from apps.api.projection import identifier, number, provider_name
from apps.market_data.fx import CurrencyConversionError, normalize_currency
from apps.market_data.models import Instrument, InstrumentIdentifier
from apps.transactions.models import Transaction


class CalculationTransaction(NamedTuple):
    """Fields selected by the private transaction calculation query."""

    id: UUID
    account_id: UUID
    instrument_id: UUID
    trade_date: date
    settlement_date: date | None
    operation_type: str
    quantity: Decimal
    net_amount: Decimal
    unit_price: Decimal | None
    fee: Decimal
    currency: str
    base_currency: str
    base_net_amount: Decimal | None
    base_unit_price: Decimal | None
    base_fee: Decimal | None
    fx_rate_to_base: Decimal | None
    fx_rate_date: date | None
    fx_source: str
    market: str
    is_saveback: bool
    raw_metadata: dict[str, Any]
    account__name: str
    account__provider__name: str | None
    account__provider_label: str


_FUND_OPERATION_LABELS = {
    Transaction.OperationType.BUY.value: "SUSCRIPCION",
    Transaction.OperationType.SELL.value: "REEMBOLSO",
    Transaction.OperationType.TRANSFER_IN.value: "SUSCR.POR TRASPASO I",
    Transaction.OperationType.TRANSFER_OUT.value: "REEMB.POR TRASPASO I",
}
_POSITION_OPERATION_LABELS = {
    Transaction.OperationType.BUY.value: "Compra",
    Transaction.OperationType.SELL.value: "Venta",
}


def calculation_operation_label(kind: str, operation_type: str) -> str:
    """Map canonical operations to calculation labels, independent of provider labels."""
    labels = _FUND_OPERATION_LABELS if kind == Instrument.Kind.FUND else _POSITION_OPERATION_LABELS
    return labels.get(operation_type, operation_type)


def _calculation_operation_label(item: Transaction) -> str:
    return calculation_operation_label(item.instrument.kind, item.operation_type)


def calculation_identifier_scheme(kind: str) -> str:
    if kind == Instrument.Kind.CRYPTO:
        return InstrumentIdentifier.Scheme.CRYPTO_SYMBOL
    return InstrumentIdentifier.Scheme.ISIN


def _transaction_calculation_row(item: Transaction) -> dict[str, Any]:
    """Build the legacy-shaped record consumed by pure calculation modules."""
    instrument = item.instrument
    return calculation_row(
        item,
        kind=instrument.kind,
        identity=identifier(instrument, calculation_identifier_scheme(instrument.kind)),
        instrument_name=instrument.name,
        account_name=item.account.name,
        platform=provider_name(item.account),
    )


def calculation_row(
    item: CalculationTransaction | Transaction,
    *,
    kind: str,
    identity: str,
    instrument_name: str,
    account_name: str,
    platform: str,
) -> dict[str, Any]:
    is_crypto = kind == Instrument.Kind.CRYPTO
    is_fund = kind == Instrument.Kind.FUND
    operation = calculation_operation_label(kind, item.operation_type)
    try:
        quote_currency = normalize_currency(item.currency)
        base_currency = normalize_currency(item.base_currency or item.currency)
    except CurrencyConversionError:
        quote_currency = ""
        base_currency = ""
    same_currency = bool(quote_currency and quote_currency == base_currency)
    base_amount = item.base_net_amount
    if base_amount is None and same_currency:
        base_amount = item.net_amount
    base_unit_price = item.base_unit_price
    if base_unit_price is None and same_currency:
        base_unit_price = item.unit_price
    base_fee = item.base_fee
    if base_fee is None and same_currency:
        base_fee = item.fee
    row: dict[str, Any] = {
        "id": str(item.id),
        "fecha_operacion": item.trade_date.isoformat(),
        "titulos": number(item.quantity),
        "importe_neto": number(item.net_amount),
        "cuenta_id": str(item.account_id),
        "cuenta_nombre": account_name,
        "plataforma": platform,
        "tipo_operacion": operation,
        "moneda": item.currency,
        "moneda_base": item.base_currency,
        "importe_base": None if base_amount is None else number(base_amount),
        "comision_base": None if base_fee is None else number(base_fee),
        "tipo_cambio": (
            number(item.fx_rate_to_base)
            if item.fx_rate_to_base is not None
            else (1.0 if same_currency else None)
        ),
        "fecha_tipo_cambio": (
            item.fx_rate_date.isoformat() if item.fx_rate_date else item.trade_date.isoformat()
        ),
        "fuente_tipo_cambio": item.fx_source or ("identity" if same_currency else ""),
    }
    if is_fund:
        row.update(
            fecha_liquidacion=item.settlement_date.isoformat() if item.settlement_date else "",
            mercado=item.market,
            isin=identity,
            nombre_fondo=item.raw_metadata.get("legacy_name", instrument_name),
            divisa=item.currency,
            precio_neto=number(item.unit_price),
            precio_base=None if base_unit_price is None else number(base_unit_price),
        )
    else:
        row.update(
            **{("symbol" if is_crypto else "isin"): identity},
            nombre_activo=item.raw_metadata.get("legacy_name", instrument_name),
            precio_compra=number(item.unit_price),
            precio_base=None if base_unit_price is None else number(base_unit_price),
            comision=number(item.fee),
            comision_base=None if base_fee is None else number(base_fee),
        )
        if not is_crypto:
            row["es_saveback"] = item.is_saveback
    return row


def history_calculation_row(
    *,
    kind: str,
    identity: str,
    trade_date: date,
    settlement_date: date | None,
    operation_type: str,
    quantity: Decimal,
    net_amount: Decimal,
    base_amount: float,
    unit_price: Decimal | None,
) -> dict[str, Any]:
    """Project the fields consumed by monthly valuation and stock splits."""
    row = {
        ("symbol" if kind == Instrument.Kind.CRYPTO else "isin"): identity,
        "fecha_operacion": trade_date.isoformat(),
        "tipo_operacion": calculation_operation_label(kind, operation_type),
        "titulos": number(quantity),
        "importe_neto": number(net_amount),
        "importe_base": base_amount,
    }
    if kind == Instrument.Kind.FUND:
        row["fecha_liquidacion"] = settlement_date.isoformat() if settlement_date else ""
    if kind == Instrument.Kind.STOCK:
        row["precio_compra"] = number(unit_price)
    return row


def transaction_row(item: Transaction) -> dict[str, Any]:
    """Build the strict native-English transaction HTTP representation."""
    internal = _transaction_calculation_row(item)
    instrument = item.instrument
    is_crypto = instrument.kind == Instrument.Kind.CRYPTO
    unit_price_key = "precio_neto" if instrument.kind == Instrument.Kind.FUND else "precio_compra"
    base_unit_price = internal.get("precio_base")
    base_fee = internal.get("comision_base")
    if base_fee is None and item.base_fee is not None:
        base_fee = number(item.base_fee)
    row: dict[str, Any] = {
        "id": str(item.id),
        "account_id": str(item.account_id),
        "account_name": item.account.name,
        "platform": provider_name(item.account),
        "asset_name": (
            internal.get("nombre_fondo") or internal.get("nombre_activo") or instrument.name
        ),
        "trade_date": item.trade_date.isoformat(),
        "settlement_date": (
            item.settlement_date.isoformat() if item.settlement_date is not None else None
        ),
        "operation_type": item.operation_type,
        "cash_flow_type": item.cash_flow_type,
        "quantity": number(item.quantity),
        "unit_price": number(internal[unit_price_key]),
        "net_amount": number(item.net_amount),
        "fee": number(item.fee),
        "currency": item.currency,
        "base_currency": item.base_currency,
        "base_unit_price": base_unit_price,
        "base_net_amount": internal.get("importe_base"),
        "base_fee": base_fee,
        "fx_rate_to_base": internal.get("tipo_cambio"),
        "fx_rate_date": internal.get("fecha_tipo_cambio"),
        "fx_source": internal.get("fuente_tipo_cambio"),
        "market": item.market,
        "provider_operation_type": item.provider_operation_type,
    }
    row["symbol" if is_crypto else "isin"] = internal["symbol" if is_crypto else "isin"]
    if instrument.kind == Instrument.Kind.STOCK:
        row["is_saveback"] = item.is_saveback
    return row
