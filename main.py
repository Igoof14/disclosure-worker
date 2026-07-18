import logging

from fastapi import FastAPI

from service.config import settings
from service.database import create_engine, create_session_factory, create_tables
from service.gemini import LLMService
from service.models import Company, Payment
from service.repository import CompanyRepository, PaymentRepository
from service.schemas import DisclosureEventItem

logger = logging.getLogger(__name__)

app = FastAPI()

llm = LLMService()

engine = create_engine(settings.database_url)
session_factory = create_session_factory(engine)


@app.post("/pars-payment")
async def tasks(payload: DisclosureEventItem) -> dict[str, bool]:
    """Обработчик /pars-payment."""
    await create_tables(engine)

    logger.info("Request recevied for company: %s", payload.company)

    text = payload.raw_text

    result = None
    if text:
        result = await llm.pars_payment(text)
    if result and result.SecuritiesPayments:
        async with session_factory() as session:
            async with session.begin():
                company_repo = CompanyRepository(session)
                payment_repo = PaymentRepository(session)

                companies_cache: dict[str, Company] = {}
                payments_to_save: list[Payment] = []

                for item in result.SecuritiesPayments:
                    inn = item.issuer.inn

                    if inn not in companies_cache:
                        companies_cache[inn] = await company_repo.upsert_from_llm(item.issuer)

                    company = companies_cache[inn]
                    payment = payment_repo.build_from_llm(item, company_id=company.id)
                    payments_to_save.append(payment)
                    print(payment)
                await payment_repo.save_many(payments_to_save)

    return {"ok": True}
