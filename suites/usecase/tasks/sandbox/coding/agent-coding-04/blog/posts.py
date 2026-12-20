from blog.text import slugify


def post_url(title: str, year: int) -> str:
    return f"/{year}/{slugify(title)}/"
