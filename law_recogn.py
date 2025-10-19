import json
import re
from typing import List, Optional, Dict
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request, Depends
from pydantic import BaseModel
import pymorphy3

class LawLink(BaseModel):
    law_id: Optional[int] = None
    article: Optional[str] = None
    point_article: Optional[str] = None
    subpoint_article: Optional[str] = None


class LinksResponse(BaseModel):
    links: List[LawLink]


class TextRequest(BaseModel):
    text: str

class LawLinkExtractor:
    def __init__(self, law_aliases: Dict):
        self.law_aliases = law_aliases
        self.morph = pymorphy3.MorphAnalyzer()

    def normalize_law_name(self, law_text: str) -> str:
        """
        Приводит название закона к нормальной форме (лемматизация слов),
        чтобы корректно сопоставлять с aliases.
        """
        law_text = law_text
        # Убираем кавычки, номера, лишние знаки
        law_text = re.sub(r'[\"«»„“]', '', law_text)
        law_text = re.sub(r'[^а-яa-zё\s]', '', law_text)
        words = law_text.split()

        normalized_words = []
        for word in words:
            parsed = self.morph.parse(word)
            if parsed:
                lemma = parsed[0].normal_form
                normalized_words.append(lemma)
            else:
                normalized_words.append(word)
        
        normalized = " ".join(normalized_words)

        return normalized.strip()

    def normalize_text(self, text: str) -> str:
        """Приводит текст к нижнему регистру, заменяет формы слов на стандартизированные."""
        text = text.lower()
        replacements = {
            r'\bподпункт(ами|а|е|у|ов)?\b': 'пп.',
            r'\bпункт(ами|а|е|у|ов)?\b': 'п.',
            r'\bстать(я|и|е|ей|ю|ях|ям)?\b': 'ст.',
            r'\bчаст(ь|и|ях|ью|ями)?\b': 'ч.',
        }
        for pat, repl in replacements.items():
            text = re.sub(pat, repl, text)
        text = re.sub(r'\s+', ' ', text)
        return text.strip()

    def detect_law_id(self, text: str) -> Optional[int]:
        """Определяет ID закона с помощью лемматизации и точного поиска."""
        if not text:
            return None

        normalized_law = self.normalize_law_name(text)
        print(normalized_law)

        for law_id, aliases in self.law_aliases.items():
            for alias in aliases:
                if alias.lower() in normalized_law:
                    return int(law_id)

        return None
    
    # def detect_law_id(self, text: str) -> Optional[int]:
    #     """Определяет ID закона с помощью точного и нечеткого поиска."""
    #     for law_id, aliases in self.law_aliases.items():
    #         for alias in aliases:
    #             if alias.lower() in text.lower():
    #                 return int(law_id)
    #             # if fuzz.partial_ratio(alias.lower(), text.lower()) > 85:
    #             #     return int(law_id)
    #     return None

    def extract_legal_links(self, text: str) -> List[LawLink]:
        """Извлекает юридические ссылки из текста."""
        text = self.normalize_text(text)

        pattern = re.compile(
            r"""
            (?:пп?\.\s*(?P<subpoints>[а-яa-z0-9,\s\-и]*)\s*)?   # подпункты
            (?:п\.\s*(?P<points>[\d.,\-\sи]*)\s*)?              # пункты
            ст\.?\s*(?P<article>\d+[.\d\-]*)                    # статья
            [^\n,;]*?                                           # немного текста до закона
            (?P<law>(?:[А-Яа-яA-Za-zёЁ\s"№\-\(\)]+))            # название закона
            """,
            re.VERBOSE | re.IGNORECASE
        )

        matches = pattern.finditer(text)
        links: List[LawLink] = []

        def normalize_value(v: Optional[str]) -> Optional[str]:
            if not v:
                return None
            v = re.sub(r'\s+', ' ', v.strip())
            v = v.replace('и ', ',')
            v = re.sub(r',+', ',', v)
            return v.strip(',')

        for match in matches:
            subpoints = normalize_value(match.group("subpoints"))
            points = normalize_value(match.group("points"))
            article = match.group("article")
            law_text = match.group("law")

            law_id = self.detect_law_id(law_text)
            if not law_id:
                continue  # пропускаем ссылки без известного закона

            # если несколько подпунктов возвращаем отдельные LawLink
            if subpoints and ',' in subpoints:
                for sp in subpoints.split(','):
                    links.append(
                        LawLink(
                            law_id=law_id,
                            article=article,
                            point_article=points,
                            subpoint_article=sp.strip(),
                        )
                    )
            else:
                links.append(
                    LawLink(
                        law_id=law_id,
                        article=article,
                        point_article=points,
                        subpoint_article=subpoints,
                    )
                )

        return links