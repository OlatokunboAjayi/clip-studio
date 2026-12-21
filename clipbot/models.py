"""Core data types shared by every stage of the pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Word:
    text: str
    start: float
    end: float
    prob: float = 1.0


@dataclass
class Sentence:
    words: list[Word]

    @property
    def start(self) -> float:
        return self.words[0].start

    @property
    def end(self) -> float:
        return self.words[-1].end

    @property
    def text(self) -> str:
        return " ".join(w.text.strip() for w in self.words).strip()


@dataclass
class Candidate:
    source_id: str
    creator: str
    start: float
    end: float
    sentences: list[Sentence]
    features: dict = field(default_factory=dict)
    arm: str = "statement"
    score: float = 0.0
    title: str = ""
    hook_text: str = ""
    policy: str = "exploit"  # exploit | explore (random holdout = honest baseline)
    segments: list[tuple[float, float]] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.end - self.start

    @property
    def text(self) -> str:
        return " ".join(s.text for s in self.sentences)

    @property
    def words(self) -> list[Word]:
        return [w for s in self.sentences for w in s.words]

    @property
    def id(self) -> str:
        return f"{self.source_id[:10]}_{int(self.start * 10)}_{int(self.end * 10)}"
