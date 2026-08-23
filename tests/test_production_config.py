from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_streamlit_websocket_compression_is_enabled():
    config = (ROOT / ".streamlit" / "config.toml").read_text()
    assert "enableWebsocketCompression = true" in config


def test_nginx_caches_only_content_addressed_media_and_logs_bytes():
    config = (ROOT / "config" / "nginx.conf").read_text()
    assert "location ^~ /media/" in config
    assert 'Cache-Control "public, immutable"' in config
    assert "location ^~ /_stcore/stream" in config
    assert 'Cache-Control "no-store"' in config
    assert "$bytes_sent" in config
    assert "$request_time" in config


def test_two_gib_service_guardrails_and_trial_cache_limit():
    service = (ROOT / "config" / "streamlit.service").read_text()
    assert "MemoryHigh=1500M" in service
    assert "MemoryMax=1800M" in service
    assert "PYCLIM_DISK_CACHE_MB=256" in service
