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
        law_text = law_text.lower()
        # заменяем кавычки, но оставляем смысловые слова
        law_text = re.sub(r'[«»\"“”„]', ' ', law_text)
        # убираем мусор вроде скобок и номеров, но сохраняем буквы и аббревиатуры
        law_text = re.sub(r'[^а-яa-zё\s\-]', '', law_text)
        law_text = re.sub(r'\s+', ' ', law_text).strip()

        # лемматизация для приведения к нормальной форме
        words = [self.morph.parse(w)[0].normal_form for w in law_text.split()]
        return " ".join(words)

    def normalize_text(self, text: str) -> str:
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
        if not text:
            return None

        normalized_law = self.normalize_law_name(text)
        print("Normalized law:", normalized_law)

        for law_id, aliases in self.law_aliases.items():
            for alias in aliases:
                alias_norm = self.normalize_law_name(alias)

                law_words = set(normalized_law.split())
                alias_words = set(alias_norm.split())

                # считаем совпадение всех слов alias в тексте закона
                if alias_words.issubset(law_words):
                    return int(law_id)
        return None

    def extract_legal_links(self, text: str) -> List[LawLink]:
        text = self.normalize_text(text)
        print(f'text: {text}')

        pattern = re.compile(
            r"""
            (?:пп?\.\s*(?P<subpoints>[а-яa-z0-9,\s\-и]*)\s*)?            # подпункты
            (?:п\.\s*(?P<points>[а-яa-z0-9,\s\-и]*)\s*)?                 # пункты
            (?:ст\.?|стат[ьяиеийяхеи]*)\s*(?P<articles>[\d.,\-\sи]+)    # статьи (все формы)
            [^А-Яа-яA-Za-zёЁ]{0,30}                                     # разделитель
            (?P<law>                                                   # захват названия закона (неджадно)
                (?:[А-Яа-яA-Za-zёЁ\s"«»№\-\(\),]+?
                    (?:кодекс|указ|закон|постановлени[ея]|правил[а-я]*|положен[иияе]|конституци[яи])
                )
                (?:[^.;]*?)                                            # минимально захватываем текст после типа документа
            )
            (?=\s*(?:и\s+ст\.|\Z|[.;]))                                 # останавливаемся перед "и ст.", точкой/точкой с запятой или концом
            """,
            re.VERBOSE | re.IGNORECASE
        )

        matches = list(pattern.finditer(text))
        links: List[LawLink] = []

        def normalize_list(v: Optional[str]) -> List[str]:
            """Нормализует и разбивает строку в список значений."""
            if not v:
                return []
            v = re.sub(r'\s+', ' ', v.strip())
            v = v.replace(' и ', ',')
            v = re.sub(r'[;,]+', ',', v)
            parts = [p.strip() for p in re.split(r'[,\s]+', v) if p.strip()]
            return parts

        for match in matches:
            subpoints = normalize_list(match.group("subpoints"))
            points = normalize_list(match.group("points"))
            articles = normalize_list(match.group("articles"))
            law_text = match.group("law").strip()

            print(f"Detected law text: {law_text}")
            law_id = self.detect_law_id(law_text)
            if not law_id:
                continue

            # Если пункт один, используем его для всех подпунктов
            point_val = ", ".join(points) if points else None

            for art in articles:
                if not art:
                    continue

                if subpoints:
                    for sp in subpoints:
                        links.append(LawLink(
                            law_id=law_id,
                            article=art,
                            point_article=point_val,
                            subpoint_article=sp
                        ))
                else:
                    links.append(LawLink(
                        law_id=law_id,
                        article=art,
                        point_article=point_val,
                        subpoint_article=None
                    ))

        return links