from concurrent.futures import Future

from client import TestClient
from aaby.api import create_app
from aaby.contracts import Hint


def test_profile_is_server_selected_and_passed_to_agent(tmp_path):
    calls=[]
    class Runtime:
        def submit(self,turn,history,**context):
            calls.append(context)
            f=Future();f.set_result(Hint(snapshot_id='s1',text='Уточни вопрос',status='needs_context'))
            return f
    with TestClient(create_app(str(tmp_path/'profile.sqlite3'),Runtime())) as client:
        me=client.get('/v1/me').json()
        assert me['profile']['synthetic'] is True
        assert me['profile']['name']=='Алиса'
        assert client.get('/v1/me',headers={'Authorization':'Bearer demo-bob-token'}).json()['profile']['name']=='Борис'
        sid=client.post('/v1/sessions').json()['id']
        payload={'request_id':'r1','message':'Нужен доступ','page':{'snapshot_id':'s1','url':'http://demo.invalid','title':'test'}}
        assert client.post(f'/v1/sessions/{sid}/runs',json=payload).status_code==202
        assert calls[0]['profile']['name']=='Алиса'
        payload['profile']={'name':'Подмена'};payload['request_id']='r2'
        assert client.post(f'/v1/sessions/{sid}/runs',json=payload).status_code==422
