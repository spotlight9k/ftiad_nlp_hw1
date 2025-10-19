from law_recogn import *

@asynccontextmanager
async def lifespan(app: FastAPI):
    with open("law_aliases.json", "r", encoding="utf-8") as file:
        codex_aliases = json.load(file)

    app.state.extractor = LawLinkExtractor(codex_aliases)
    print("🚀 Сервис запускается...")
    yield
    del app.state.extractor
    print("🛑 Сервис завершается...")


def get_extractor(request: Request) -> LawLinkExtractor:
    return request.app.state.extractor


app = FastAPI(
    title="Law Links Service",
    description="Сервис для выделения юридических ссылок из текста",
    version="1.0.0",
    lifespan=lifespan
)

@app.post("/detect", response_model=LinksResponse)
async def get_law_links(
    data: TextRequest,
    extractor: LawLinkExtractor = Depends(get_extractor)
) -> LinksResponse:
    """
    Принимает текст и возвращает список юридических ссылок (только с найденным law_id)
    """
    links = extractor.extract_legal_links(data.text)
    return LinksResponse(links=links)


@app.get("/health")
async def health_check():
    """Проверка состояния сервиса"""
    return {"status": "healthy"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8978)