"""Local disposable CI-only identity isolation for independent project witnesses."""
from starlette.testclient import TestClient

def sign_in_fresh_project_fixture(client,name,password):
    """Use genuine admin invitation/signup/login; leave production quota unchanged."""
    assert isinstance(client,TestClient) and client.base_url.scheme=="https" and client.base_url.host=="desk.example"
    assert name in ("package_api","package_phone","model_iv_api","setup_batch_owner","setup_batch_other")
    admin=client.post("/api/auth/login",json={"username":"owner","password":password})
    assert admin.status_code==200,admin.text
    invite=client.post("/api/admin/invites",json={"username":name,"role":"trader"})
    assert invite.status_code==201,invite.text
    out=client.post("/api/auth/logout",json={});assert out.is_success,out.text
    signed=client.post("/api/auth/signup",json={"username":name,"password":password,"invite":invite.json()["invite"]})
    assert signed.status_code==201,signed.text
    logged=client.post("/api/auth/login",json={"username":name,"password":password})
    assert logged.status_code==200,logged.text
    assert logged.json()["username"]==name
