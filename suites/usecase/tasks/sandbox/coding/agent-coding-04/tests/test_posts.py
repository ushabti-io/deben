from blog.posts import post_url
from blog.text import slugify
def test_slugify():
    assert slugify("Hello, World!") == "hello-world"
    assert slugify("  Local LLMs on an M5 Max  ") == "local-llms-on-an-m5-max"
    assert slugify("Crème brûlée & café") == "creme-brulee-cafe"
    assert slugify("a -- b__c") == "a-b-c"
    assert slugify("!!!") == ""
def test_url():
    assert post_url("Speculative Decoding: MTP vs DFlash", 2026) == "/2026/speculative-decoding-mtp-vs-dflash/"
