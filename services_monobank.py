import aiohttp
from typing import Optional

MONO_API_BASE = "https://api.monobank.ua"


class MonobankClient:
    """Клиент официального интернет-эквайринга Monobank (ФОП: карта, Apple Pay, Google Pay)."""

    def __init__(self, token: str, webhook_base_url: str = ""):
        self.token = token
        self.webhook_base_url = webhook_base_url.rstrip("/")

    @property
    def enabled(self) -> bool:
        return bool(self.token)

    async def create_invoice(
        self,
        order_code: str,
        amount_uah: float,
        description: str,
        redirect_url: Optional[str] = None,
    ) -> dict:
        if not self.enabled:
            raise RuntimeError("MONO_TOKEN не настроен в .env")

        amount_kop = int(round(amount_uah * 100))
        payload: dict = {
            "amount": amount_kop,
            "ccy": 980,  # UAH
            "merchantPaymInfo": {
                "reference": order_code,
                "destination": description[:120],
            },
            "validity": 3600,
        }
        if self.webhook_base_url:
            payload["webHookUrl"] = f"{self.webhook_base_url}/webhook/monobank"
        if redirect_url:
            payload["redirectUrl"] = redirect_url

        headers = {
            "X-Token": self.token,
            "Content-Type": "application/json",
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{MONO_API_BASE}/api/merchant/invoice/create",
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                data = await resp.json()
                if resp.status != 200:
                    raise RuntimeError(f"Monobank API error ({resp.status}): {data}")
                return data  # {"invoiceId": "...", "pageUrl": "..."}

    async def get_invoice_status(self, invoice_id: str) -> dict:
        headers = {"X-Token": self.token}
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{MONO_API_BASE}/api/merchant/invoice/status",
                params={"invoiceId": invoice_id},
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                data = await resp.json()
                if resp.status != 200:
                    raise RuntimeError(f"Monobank status error ({resp.status}): {data}")
                return data
