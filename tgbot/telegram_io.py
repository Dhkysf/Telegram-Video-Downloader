"""Telegram API retry wrapper and message/upload helpers."""

from __future__ import annotations

import asyncio
from contextlib import ExitStack
import logging
from datetime import timedelta
from pathlib import Path
from typing import Awaitable, Callable, Optional, Sequence, TypeVar

from telegram import InputMediaDocument, InputMediaPhoto, Message, ReplyParameters
from telegram.error import BadRequest, Forbidden, NetworkError, RetryAfter, TelegramError, TimedOut
from telegram.ext import ContextTypes

from downloaders import PhotoFile, backoff_delay

logger = logging.getLogger("video_bot.telegram_io")

T = TypeVar("T")

# --- Telegram retry policy ------------------------------------------------------
TG_MAX_RETRY_AFTER = 2
TG_MAX_NETWORK_RETRIES = 2
UPLOAD_READ_TIMEOUT = 60.0
UPLOAD_WRITE_TIMEOUT = 120.0
UPLOAD_CONNECT_TIMEOUT = 30.0
UPLOAD_POOL_TIMEOUT = 30.0
MEDIA_GROUP_MAX = 10
ALBUM_PAUSE_SECONDS = 1.0


def _retry_after_seconds(exc: RetryAfter) -> float:
    """Return RetryAfter delay in seconds (PTB may expose int or timedelta)."""
    value = exc.retry_after
    if isinstance(value, timedelta):
        return max(value.total_seconds(), 1.0)
    return max(float(value), 1.0)


async def tg_call(action: Callable[[], Awaitable[T]], description: str) -> T:
    """Run a Telegram API call with RetryAfter and network retry handling.

    RetryAfter: sleep ``retry_after`` and retry (max 2 times). TimedOut /
    NetworkError: retry with backoff (max 2 times). BadRequest and Forbidden
    are never retried and are re-raised to the caller.
    """
    retry_after_count = 0
    network_count = 0
    while True:
        try:
            return await action()
        except RetryAfter as exc:
            if retry_after_count >= TG_MAX_RETRY_AFTER:
                raise
            retry_after_count += 1
            delay = _retry_after_seconds(exc)
            logger.warning("Telegram flood control on %s: sleeping %.0f s", description, delay)
            await asyncio.sleep(delay)
        except (BadRequest, Forbidden):
            raise  # BadRequest subclasses NetworkError; it must not be retried.
        except (TimedOut, NetworkError) as exc:
            if network_count >= TG_MAX_NETWORK_RETRIES:
                raise
            network_count += 1
            delay = backoff_delay(network_count)
            logger.warning(
                "Telegram %s on %s: retrying in %.1f s (%d/%d)",
                type(exc).__name__, description, delay, network_count, TG_MAX_NETWORK_RETRIES,
            )
            await asyncio.sleep(delay)


async def safe_reply(message: Message, text: str, parse_mode: Optional[str] = None) -> Optional[Message]:
    """Reply to a message; BadRequest is ignored, Forbidden is logged at INFO."""
    try:
        return await tg_call(lambda: message.reply_text(text, parse_mode=parse_mode), "reply")
    except Forbidden:
        logger.info("Chat %s blocked the bot; reply skipped", message.chat_id)
    except BadRequest as exc:
        logger.debug("Ignoring BadRequest on reply: %s", exc)
    return None


async def safe_edit(status: Optional[Message], text: str) -> None:
    """Edit the status message; BadRequest and Forbidden are ignored."""
    if status is None:
        return
    try:
        await tg_call(lambda: status.edit_text(text), "edit status")
    except Forbidden:
        logger.info("Chat %s blocked the bot; status edit skipped", getattr(status, "chat_id", "?"))
    except BadRequest as exc:
        logger.debug("Ignoring BadRequest on edit: %s", exc)


async def safe_delete(message: Optional[Message]) -> bool:
    """Delete a message; BadRequest, Forbidden, and TelegramError are ignored."""
    if message is None:
        return False
    try:
        await tg_call(message.delete, "delete message")
        return True
    except Forbidden:
        logger.info("Chat %s blocked the bot; message delete skipped", getattr(message, "chat_id", "?"))
    except BadRequest as exc:
        logger.debug("Ignoring BadRequest on delete: %s", exc)
    except TelegramError as exc:
        logger.warning("Ignoring %s on delete: %s", type(exc).__name__, exc)
    return False


async def send_video_file(
    context: ContextTypes.DEFAULT_TYPE,
    message: Message,
    path: Path,
    caption: str,
    audio_only: bool = False,
) -> None:
    """Upload a video (or audio for audio-only sites) as a reply, with retries."""
    common = {
        "chat_id": message.chat_id,
        "caption": caption,
        "reply_parameters": ReplyParameters(
            message_id=message.message_id, allow_sending_without_reply=True
        ),
        "message_thread_id": message.message_thread_id if message.is_topic_message else None,
        "read_timeout": UPLOAD_READ_TIMEOUT,
        "write_timeout": UPLOAD_WRITE_TIMEOUT,
        "connect_timeout": UPLOAD_CONNECT_TIMEOUT,
        "pool_timeout": UPLOAD_POOL_TIMEOUT,
    }

    async def _upload() -> Message:
        # The file is reopened on every retry because a failed upload consumes the stream.
        with open(path, "rb") as media:
            if audio_only:
                return await context.bot.send_audio(audio=media, filename=path.name, **common)
            return await context.bot.send_video(video=media, supports_streaming=True, **common)

    await tg_call(_upload, "send_audio" if audio_only else "send_video")


def _chunk_photos(photos: Sequence[PhotoFile]) -> list[tuple[bool, list[PhotoFile]]]:
    """Split photos into <=10-item chunks in slide order without mixing photos and documents."""
    chunks: list[tuple[bool, list[PhotoFile]]] = []
    for photo in photos:
        if not chunks or chunks[-1][0] != photo.document_only or len(chunks[-1][1]) >= MEDIA_GROUP_MAX:
            chunks.append((photo.document_only, [photo]))
        else:
            chunks[-1][1].append(photo)
    return chunks


async def send_photo_set(
    context: ContextTypes.DEFAULT_TYPE,
    message: Message,
    photos: Sequence[PhotoFile],
    caption: str,
) -> None:
    """Upload slideshow photos as <=10-item albums (or single items), falling back to documents."""
    common = {
        "chat_id": message.chat_id,
        "reply_parameters": ReplyParameters(
            message_id=message.message_id, allow_sending_without_reply=True
        ),
        "message_thread_id": message.message_thread_id if message.is_topic_message else None,
        "read_timeout": UPLOAD_READ_TIMEOUT,
        "write_timeout": UPLOAD_WRITE_TIMEOUT,
        "connect_timeout": UPLOAD_CONNECT_TIMEOUT,
        "pool_timeout": UPLOAD_POOL_TIMEOUT,
    }

    async def _send_chunk(chunk: Sequence[PhotoFile], chunk_caption: Optional[str], as_document: bool) -> None:
        async def _upload() -> object:
            with ExitStack() as stack:
                if len(chunk) == 1:
                    f = stack.enter_context(open(chunk[0].path, "rb"))
                    if as_document:
                        return await context.bot.send_document(
                            document=f, filename=chunk[0].path.name, caption=chunk_caption, **common
                        )
                    return await context.bot.send_photo(
                        photo=f, filename=chunk[0].path.name, caption=chunk_caption, **common
                    )
                media = []
                for idx, item in enumerate(chunk):
                    f = stack.enter_context(open(item.path, "rb"))
                    item_caption = chunk_caption if idx == 0 else None
                    if as_document:
                        media.append(InputMediaDocument(media=f, filename=item.path.name, caption=item_caption))
                    else:
                        media.append(InputMediaPhoto(media=f, filename=item.path.name, caption=item_caption))
                return await context.bot.send_media_group(media=media, **common)

        desc = "send_document" if as_document else ("send_photo" if len(chunk) == 1 else "send_media_group")
        await tg_call(_upload, desc)

    for idx, (doc_only, chunk) in enumerate(_chunk_photos(photos)):
        if idx > 0 and ALBUM_PAUSE_SECONDS > 0:
            await asyncio.sleep(ALBUM_PAUSE_SECONDS)
        chunk_caption = caption if idx == 0 else None
        try:
            await _send_chunk(chunk, chunk_caption, as_document=doc_only)
        except BadRequest as exc:
            if doc_only:
                raise
            logger.warning("Photo chunk rejected (%s); resending as document(s)", exc)
            await _send_chunk(chunk, chunk_caption, as_document=True)
