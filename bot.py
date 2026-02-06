import asyncio
import logging
import os
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from dotenv import load_dotenv

from db import Database

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class AdminInput(StatesGroup):
    waiting_caption = State()
    waiting_add_channel = State()
    waiting_remove_channel = State()
    waiting_add_schedule = State()
    waiting_remove_schedule = State()


def parse_admin_ids(raw: str) -> set[int]:
    return {int(item.strip()) for item in raw.split(",") if item.strip()}


def admin_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Texto descripción", callback_data="set_caption")],
            [InlineKeyboardButton(text="➕ Agregar canal", callback_data="add_channel")],
            [InlineKeyboardButton(text="➖ Quitar canal", callback_data="remove_channel")],
            [InlineKeyboardButton(text="🕒 Agregar horario", callback_data="add_schedule")],
            [InlineKeyboardButton(text="🗑 Quitar horario", callback_data="remove_schedule")],
            [InlineKeyboardButton(text="📋 Ver estado", callback_data="show_status")],
        ]
    )


class TelegramManagerBot:
    def __init__(self) -> None:
        load_dotenv()
        token = os.getenv("BOT_TOKEN", "")
        if not token:
            raise RuntimeError("BOT_TOKEN no configurado")

        self.source_channel_id = int(os.getenv("SOURCE_CHANNEL_ID", "0"))
        if self.source_channel_id == 0:
            raise RuntimeError("SOURCE_CHANNEL_ID no configurado")

        self.timezone = os.getenv("TIMEZONE", "UTC")
        self.admin_user_ids = parse_admin_ids(os.getenv("ADMIN_USER_IDS", ""))

        self.bot = Bot(token=token, parse_mode=ParseMode.HTML)
        self.dp = Dispatcher(storage=MemoryStorage())
        self.db = Database("bot_data.db")
        self.scheduler = AsyncIOScheduler(timezone=self.timezone)

        self._register_handlers()

    def _register_handlers(self) -> None:
        self.dp.message.register(self.handle_start, Command("start"))
        self.dp.callback_query.register(self.handle_menu_click)

        self.dp.message.register(self.receive_caption, AdminInput.waiting_caption)
        self.dp.message.register(self.receive_add_channel, AdminInput.waiting_add_channel)
        self.dp.message.register(self.receive_remove_channel, AdminInput.waiting_remove_channel)
        self.dp.message.register(self.receive_add_schedule, AdminInput.waiting_add_schedule)
        self.dp.message.register(self.receive_remove_schedule, AdminInput.waiting_remove_schedule)

        self.dp.channel_post.register(self.on_channel_post, F.chat.id == self.source_channel_id)

    async def _is_admin(self, user_id: int) -> bool:
        return user_id in self.admin_user_ids

    async def handle_start(self, message: Message, state: FSMContext) -> None:
        if not message.from_user or not await self._is_admin(message.from_user.id):
            await message.answer("No autorizado.")
            return

        await state.clear()
        await message.answer("Panel de administración", reply_markup=admin_menu())

    async def handle_menu_click(self, callback: CallbackQuery, state: FSMContext) -> None:
        if not callback.from_user or not await self._is_admin(callback.from_user.id):
            await callback.answer("No autorizado", show_alert=True)
            return

        action = callback.data
        if action == "set_caption":
            await state.set_state(AdminInput.waiting_caption)
            await callback.message.answer("Envía el nuevo texto base para las descripciones.")
        elif action == "add_channel":
            await state.set_state(AdminInput.waiting_add_channel)
            await callback.message.answer("Envía el ID del canal destino (ej. -1001234567890).")
        elif action == "remove_channel":
            await state.set_state(AdminInput.waiting_remove_channel)
            await callback.message.answer("Envía el ID del canal a eliminar.")
        elif action == "add_schedule":
            await state.set_state(AdminInput.waiting_add_schedule)
            await callback.message.answer("Envía horario en formato HH:MM (24h).")
        elif action == "remove_schedule":
            await state.set_state(AdminInput.waiting_remove_schedule)
            await callback.message.answer("Envía horario HH:MM a eliminar.")
        elif action == "show_status":
            caption = await self.db.get_setting("caption_template") or "(sin definir)"
            channels = await self.db.list_channels()
            schedules = await self.db.list_schedules()
            msg = (
                f"<b>Texto:</b> {caption}\n"
                f"<b>Canales destino:</b> {', '.join(map(str, channels)) if channels else '(ninguno)'}\n"
                f"<b>Horarios:</b> {', '.join(schedules) if schedules else '(ninguno)'}"
            )
            await callback.message.answer(msg)
        await callback.answer()

    async def receive_caption(self, message: Message, state: FSMContext) -> None:
        await self.db.set_setting("caption_template", message.text or "")
        await state.clear()
        await message.answer("Texto actualizado.", reply_markup=admin_menu())

    async def receive_add_channel(self, message: Message, state: FSMContext) -> None:
        try:
            chat_id = int((message.text or "").strip())
            await self.db.add_channel(chat_id)
            await message.answer(f"Canal {chat_id} agregado.")
        except ValueError:
            await message.answer("ID inválido.")
        finally:
            await state.clear()
            await message.answer("Listo.", reply_markup=admin_menu())

    async def receive_remove_channel(self, message: Message, state: FSMContext) -> None:
        try:
            chat_id = int((message.text or "").strip())
            await self.db.remove_channel(chat_id)
            await message.answer(f"Canal {chat_id} eliminado.")
        except ValueError:
            await message.answer("ID inválido.")
        finally:
            await state.clear()
            await message.answer("Listo.", reply_markup=admin_menu())

    async def receive_add_schedule(self, message: Message, state: FSMContext) -> None:
        value = (message.text or "").strip()
        if not self._valid_hhmm(value):
            await message.answer("Formato inválido. Usa HH:MM")
            return
        await self.db.add_schedule(value)
        await self.reload_scheduler()
        await state.clear()
        await message.answer(f"Horario {value} agregado.", reply_markup=admin_menu())

    async def receive_remove_schedule(self, message: Message, state: FSMContext) -> None:
        value = (message.text or "").strip()
        await self.db.remove_schedule(value)
        await self.reload_scheduler()
        await state.clear()
        await message.answer(f"Horario {value} eliminado.", reply_markup=admin_menu())

    async def on_channel_post(self, message: Message) -> None:
        if not (message.photo or message.video):
            return

        template = await self.db.get_setting("caption_template") or ""
        original_caption = message.caption or ""
        final_caption = self._build_caption(template, original_caption)

        await self.db.enqueue_content(
            source_chat_id=message.chat.id,
            source_message_id=message.message_id,
            final_caption=final_caption,
            media_type="photo" if message.photo else "video",
        )
        logger.info("Contenido en cola: %s", message.message_id)

    async def run_dispatch(self) -> None:
        pending = await self.db.get_pending_content()
        if not pending:
            logger.info("No hay contenido pendiente en %s", datetime.now().isoformat())
            return

        channels = await self.db.list_channels()
        if not channels:
            logger.warning("No hay canales destino configurados.")
            return

        for item in pending:
            content_id, source_chat_id, source_message_id, final_caption = item
            all_ok = True
            for channel_id in channels:
                try:
                    await self.bot.copy_message(
                        chat_id=channel_id,
                        from_chat_id=source_chat_id,
                        message_id=source_message_id,
                        caption=final_caption,
                    )
                    await self.db.log_dispatch(content_id, channel_id, "sent", "")
                except Exception as exc:  # noqa: BLE001
                    all_ok = False
                    await self.db.log_dispatch(content_id, channel_id, "failed", str(exc))
                    logger.exception("Error enviando a %s", channel_id)

            if all_ok:
                await self.db.mark_content_sent(content_id)

    async def reload_scheduler(self) -> None:
        self.scheduler.remove_all_jobs()
        schedules = await self.db.list_schedules()
        for value in schedules:
            hour, minute = value.split(":")
            self.scheduler.add_job(
                self.run_dispatch,
                CronTrigger(hour=int(hour), minute=int(minute), timezone=self.timezone),
                id=f"dispatch_{value}",
                replace_existing=True,
            )
        logger.info("Scheduler recargado con horarios: %s", schedules)

    @staticmethod
    def _build_caption(template: str, original_caption: str) -> str:
        if "{original}" in template:
            return template.replace("{original}", original_caption)
        if template.strip():
            return template
        return original_caption

    @staticmethod
    def _valid_hhmm(value: str) -> bool:
        try:
            datetime.strptime(value, "%H:%M")
            return True
        except ValueError:
            return False

    async def start(self) -> None:
        await self.db.init()
        await self.reload_scheduler()
        self.scheduler.start()
        await self.dp.start_polling(self.bot)


async def main() -> None:
    app = TelegramManagerBot()
    await app.start()


if __name__ == "__main__":
    asyncio.run(main())
