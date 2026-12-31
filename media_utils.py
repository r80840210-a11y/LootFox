from pathlib import Path
from typing import Optional

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, FSInputFile, Message

BANNER_PATH = Path(__file__).resolve().parent / "banner.jpg"
_CACHED_BANNER_FILE_ID: Optional[str] = None
MAX_CAPTION_LEN = 1024


def _trim_caption(text: str) -> str:
    if len(text) <= MAX_CAPTION_LEN:
        return text
    return text[: MAX_CAPTION_LEN - 20].rstrip() + "\n..."


def _get_banner_input():
    if _CACHED_BANNER_FILE_ID:
        return _CACHED_BANNER_FILE_ID
    return FSInputFile(BANNER_PATH)


async def send_banner(
    message: Message,
    text: str,
    reply_markup=None,
    parse_mode: Optional[str] = "HTML",
) -> Message:
    """Отправляет сообщение с баннером banner.jpg (кэширует file_id после первой отправки)."""
    global _CACHED_BANNER_FILE_ID
    if BANNER_PATH.exists():
        caption = _trim_caption(text)
        try:
            sent = await message.answer_photo(
                photo=_get_banner_input(),
                caption=caption,
                reply_markup=reply_markup,
                parse_mode=parse_mode,
            )
            if sent.photo:
                _CACHED_BANNER_FILE_ID = sent.photo[-1].file_id
            return sent
        except TelegramBadRequest:
            # Если кэшированный file_id вдруг устарел — загружаем файл заново
            if _CACHED_BANNER_FILE_ID:
                _CACHED_BANNER_FILE_ID = None
                sent = await message.answer_photo(
                    photo=FSInputFile(BANNER_PATH),
                    caption=caption,
                    reply_markup=reply_markup,
                    parse_mode=parse_mode,
                )
                if sent.photo:
                    _CACHED_BANNER_FILE_ID = sent.photo[-1].file_id
                return sent
        except Exception:
            # На любой ошибке отправки фото всё равно отвечаем текстом, чтобы бот не молчал
            pass
    return await message.answer(text, reply_markup=reply_markup, parse_mode=parse_mode)


async def edit_banner(
    call: CallbackQuery,
    text: str,
    reply_markup=None,
    parse_mode: Optional[str] = "HTML",
) -> None:
    """
    Обновляет экран с баннером:
    - Если сообщение уже с фото — меняет подпись (edit_caption).
    - Если сообщение без фото — удаляет старое и присылает новое с баннером.
    """
    msg = call.message
    if BANNER_PATH.exists() and msg.photo:
        try:
            await msg.edit_caption(
                caption=_trim_caption(text),
                reply_markup=reply_markup,
                parse_mode=parse_mode,
            )
            return
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc).lower():
                return
            # Если не удалось отредактировать caption — пересоздаём сообщение ниже

    if BANNER_PATH.exists():
        try:
            await msg.delete()
        except Exception:
            pass
        await send_banner(msg, text, reply_markup=reply_markup, parse_mode=parse_mode)
        return

    try:
        await msg.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise
