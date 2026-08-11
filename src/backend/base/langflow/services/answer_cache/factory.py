"""Factory for creating AnswerCacheService instances."""

from langflow.services.answer_cache.service import AnswerCacheService
from langflow.services.factory import ServiceFactory


class AnswerCacheServiceFactory(ServiceFactory):
    """Factory for creating AnswerCacheService instances."""

    def __init__(self):
        super().__init__(AnswerCacheService)

    def create(self):
        return AnswerCacheService()
