from pydantic import BaseModel
from typing import List, Optional


class DocumentStatus(BaseModel):
    status: str
    word_count: int


class DocumentWords(BaseModel):
    words: List[str]


class DocumentUploadResponse(BaseModel):
    document_id: str
    status: str


class DocumentTokens(BaseModel):
    tokens: List[str]
    pages: List[int]
    page_count: int
    weights: List[int]


class DocumentAskRequest(BaseModel):
    question: str


class Citation(BaseModel):
    page: int
    excerpt: str


class DocumentAskResponse(BaseModel):
    document_id: str
    found: bool
    answer: str
    citation: Optional[Citation] = None


