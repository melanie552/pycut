from dataclasses import dataclass
from typing import Optional


@dataclass
class Project:
    id: Optional[int]
    name: str
    file_path: str
    thumbnail_path: Optional[str]
    duration: Optional[float]
    created_at: str
    updated_at: str