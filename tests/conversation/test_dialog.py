"""대화 통합 (HCX·네트워크·Redis 없음, 가짜 KOSIS) — T1 NEW → T2 REFILTER → T3 RECHART → T4 HCX 판별, 재전송·충돌·복구"""
from tests import fake_kosis
from tests.helpers import env, run


def test_dialog_scenario(tmp_path):
    storage = tmp_path / "storage"
    fake_kosis.build(storage / "kosis_data")
    r = run(["-m", "tests.conversation_scenario"], environ=env(STORAGE_DIR=str(storage), HCX_API_KEY="test-key",
                                                               REDIS_URL="", CHAT_HISTORY="off"))
    print(r.stdout)
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-4000:]
    assert '"CONVERSATION": "PASS"' in r.stdout
