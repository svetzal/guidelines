"""A project that has not said which literals are its business rules."""


def surcharge(weight: int) -> int:
    """The surcharge for a parcel, in cents."""
    return 20 if weight > 500 else 0


async def quote(source, parcel: str) -> int:
    """The surcharge for a parcel that a source knows the weight of."""
    return surcharge(await source.weight(parcel))
