# 暗号通信（HTTPS）の入口。asyncioが import ssl で探す。土台に入っていなくてもGitHubと話せるように、OSにも入れておく
# これが無いと更新を受け取れなくなり、USBでしか直せない（土台5と6で起きた）。消さないこと
try:
    import tls as _t
except ImportError:         # 古いMicroPython
    import ussl as _t

PROTOCOL_TLS_CLIENT = _t.PROTOCOL_TLS_CLIENT
PROTOCOL_TLS_SERVER = _t.PROTOCOL_TLS_SERVER
CERT_NONE = _t.CERT_NONE


def SSLContext(kind):
    c = _t.SSLContext(kind)
    c.verify_mode = CERT_NONE       # 中身は署名で確かめるので、証明書は見ない
    return c
