import pytest


@pytest.fixture(autouse=True)
def offline_models(settings):
    """Deterministic tests never download models or reach a broker; individual tests opt in to embeddings."""
    settings.POLICY_EMBEDDINGS = "off"
    settings.POLICY_RERANKER = "off"
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.CELERY_TASK_EAGER_PROPAGATES = True
