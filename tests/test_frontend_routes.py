from html.parser import HTMLParser
import pytest
from backend.app import app


class PageStructure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.scripts = set()

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if 'id' in attributes:
            self.ids.add(attributes['id'])
        if tag == 'script' and 'src' in attributes:
            self.scripts.add(attributes['src'])


@pytest.mark.parametrize('path', ['/', '/convert', '/tools', '/inspect', '/api', '/about', '/docs', '/privacy'])
def test_conversion_workspace_is_exclusive_to_conversion_route(path):
    response = app.test_client().get(path)
    assert response.status_code == 200
    page = PageStructure()
    page.feed(response.get_data(as_text=True))
    assert ('file-input' in page.ids) == (path == '/convert')
    assert ('convert-button' in page.ids) == (path == '/convert')
    assert ('/static/app.js' in page.scripts) == (path == '/convert')
    assert 'availability-filter' not in page.ids
