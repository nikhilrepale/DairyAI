"""V3.28 owner photo review CSS must be served by the FastAPI app."""
from fastapi.testclient import TestClient
from app.main import app


def test_photo_review_css_is_available_and_not_html():
    with TestClient(app) as client:
        response = client.get('/scan-review-v328.css')
    assert response.status_code == 200
    assert 'text/css' in response.headers['content-type']
    assert '.scan-split' in response.text
    assert '.scan-photo-column' in response.text
