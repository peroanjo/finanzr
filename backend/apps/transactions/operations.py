from apps.market_data.models import Instrument
from apps.transactions.models import Transaction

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
