"""Trade Republic Saveback classification shared by writes and calculations."""


def is_trade_republic_saveback(provider: object, flagged: object) -> bool:
    return bool(flagged) and "trade republic" in str(provider).casefold()
