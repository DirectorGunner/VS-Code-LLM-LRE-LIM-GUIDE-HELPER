"""Static OpenAI-compatible client mixins."""

from .chat import OpenAICompatChat
from .embeddings import OpenAICompatEmbeddings

__all__ = ["OpenAICompatChat", "OpenAICompatEmbeddings"]
