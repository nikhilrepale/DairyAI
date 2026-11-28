"""Exercise the FCM message builder without real Firebase or database access."""
import ast
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode


def test_farmer_push_uses_branded_web_notification_and_scoped_link():
    source = Path(__file__).parents[1] / 'app' / 'services' / 'fcm_push.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    builder = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                   and node.name == '_farmer_push_message')
    namespace = {'urlencode': urlencode}
    exec(compile(ast.Module(body=[builder], type_ignores=[]), str(source), 'exec'), namespace)
    wrap = lambda **kwargs: SimpleNamespace(**kwargs)
    fake_messaging = SimpleNamespace(Message=wrap, Notification=wrap,
                                     WebpushConfig=wrap, WebpushNotification=wrap,
                                     WebpushFCMOptions=wrap)
    note = SimpleNamespace(id=123, title='दुधाची नोंद', message='१० लिटर', kind='MILK')
    result = namespace['_farmer_push_message'](fake_messaging, 'https://dairyai.example', note, 'token')
    assert result.token == 'token'
    assert result.notification.title == 'माझी डेअरी · दुधाची नोंद'
    assert result.webpush.notification.icon == 'https://dairyai.example/icons/icon-192.png'
    assert result.webpush.notification.badge == 'https://dairyai.example/icons/icon-192.png'
    assert result.webpush.notification.language == 'mr'
    assert result.webpush.notification.data['notice_id'] == '123'
    assert result.webpush.fcm_options.link == 'https://dairyai.example/farmer/?inbox=1&notice=123'
    assert result.data['notification_id'] == '123'
