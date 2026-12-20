def total_pages(n_items: int, per_page: int) -> int:
    """Number of pages needed to show n_items, per_page per page (at least 1)."""
    return max(1, n_items // per_page)


def paginate(items: list, page: int, per_page: int = 10) -> list:
    """Return the items on a 1-based page number. Pages past the end are empty."""
    start = page * per_page
    return items[start:start + per_page]
