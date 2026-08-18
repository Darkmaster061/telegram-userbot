import asyncio
import os
import json
from aiohttp import web
from pyrogram import Client, filters
from pyrogram.raw import functions, types
from pyrogram.errors import (
    FloodWait,
    UserAlreadyParticipant,
    InviteHashExpired,
    InviteHashInvalid,
    ChannelPrivate,
    PeerIdInvalid
)

API_ID = int(os.getenv("API_ID", "2040"))
API_HASH = os.getenv("API_HASH", "b18441a1ff607e10a989891a5462e627")
SESSION_NAME = "clear_folder_userbot"
FOLDER_NAME = "CLEAR"
WHITELIST_FILE = "whitelist.json"

app = Client(SESSION_NAME, api_id=API_ID, api_hash=API_HASH)

def load_whitelist() -> set:
    if os.path.exists(WHITELIST_FILE):
        try:
            with open(WHITELIST_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()
    return set()

def save_whitelist(whitelist: set):
    with open(WHITELIST_FILE, "w", encoding="utf-8") as f:
        json.dump(list(whitelist), f, ensure_ascii=False, indent=2)

whitelist_chats = load_whitelist()

async def get_or_create_clear_folder(client: Client) -> types.DialogFilter:
    dialog_filters = await client.invoke(functions.messages.GetDialogFilters())
    for f in dialog_filters.filters:
        if isinstance(f, types.DialogFilter):
            title = f.title.text if hasattr(f.title, "text") else str(f.title)
            if title.strip().upper() == FOLDER_NAME:
                return f

    used_ids = [f.id for f in dialog_filters.filters if hasattr(f, "id")]
    new_id = 2
    while new_id in used_ids and new_id < 100:
        new_id += 1

    title_obj = types.TextWithEntities(text=FOLDER_NAME, entities=[]) if hasattr(types, "TextWithEntities") else FOLDER_NAME

    new_filter = types.DialogFilter(
        id=new_id,
        title=title_obj,
        pinned_peers=[],
        include_peers=[],
        exclude_peers=[],
        contacts=False,
        non_contacts=False,
        groups=False,
        broadcasts=False,
        bots=False,
        exclude_muted=False,
        exclude_read=False,
        exclude_archived=False
    )
    await client.invoke(functions.messages.UpdateDialogFilter(id=new_id, filter=new_filter))
    return new_filter

async def add_chat_to_clear_folder(client: Client, chat_id: int):
    f = await get_or_create_clear_folder(client)
    input_peer = await client.resolve_peer(chat_id)
    current_peers = list(f.include_peers)
    for peer in current_peers:
        if (isinstance(peer, types.InputPeerChannel) and isinstance(input_peer, types.InputPeerChannel) and peer.channel_id == input_peer.channel_id) or \
           (isinstance(peer, types.InputPeerChat) and isinstance(input_peer, types.InputPeerChat) and peer.chat_id == input_peer.chat_id):
            return
    current_peers.append(input_peer)
    f.include_peers = current_peers
    await client.invoke(functions.messages.UpdateDialogFilter(id=f.id, filter=f))

async def get_folder_chat_ids(client: Client) -> list[int]:
    f = await get_or_create_clear_folder(client)
    chat_ids = []
    for peer in f.include_peers:
        if isinstance(peer, types.InputPeerChannel):
            chat_ids.append(int(f"-100{peer.channel_id}"))
        elif isinstance(peer, types.InputPeerChat):
            chat_ids.append(-peer.chat_id)
        elif isinstance(peer, types.InputPeerUser):
            chat_ids.append(peer.user_id)
    return chat_ids

async def remove_all_from_clear_folder(client: Client):
    f = await get_or_create_clear_folder(client)
    f.include_peers = []
    await client.invoke(functions.messages.UpdateDialogFilter(id=f.id, filter=f))

@app.on_message(filters.me & filters.command(["join", "j"], prefixes=["/", "."]))
async def join_handler(client: Client, message):
    if len(message.command) < 2:
        return await message.edit_text("ℹ️ نحوه استفاده:\n`/join @username` یا `/join لینک`")
    target = message.command[1].strip()
    await message.edit_text(f"⏳ در حال عضویت در: `{target}` ...")
    try:
        chat = await client.join_chat(target)
        await add_chat_to_clear_folder(client, chat.id)
        await message.edit_text(f"✅ عضو شدم: **{chat.title}** (`{chat.id}`)\n📁 به پوشه `{FOLDER_NAME}` اضافه شد.")
    except UserAlreadyParticipant:
        chat = await client.get_chat(target)
        await add_chat_to_clear_folder(client, chat.id)
        await message.edit_text(f"⚠️ از قبل عضو بودید! به پوشه `{FOLDER_NAME}` رفت.")
    except FloodWait as e:
        await message.edit_text(f"🛑 محدودیت FloodWait: {e.value} ثانیه صبر کنید.")
    except Exception as e:
        await message.edit_text(f"❌ خطا: `{e}`")

@app.on_message(filters.me & filters.forwarded)
async def auto_join_forwarded(client: Client, message):
    if message.forward_from_chat and message.forward_from_chat.type.name in ["CHANNEL", "SUPERGROUP"]:
        chat = message.forward_from_chat
        try:
            await client.join_chat(chat.id)
            await add_chat_to_clear_folder(client, chat.id)
            await message.reply_text(f"✅ عضویت خودکار از فوروارد: `{chat.title}` به `{FOLDER_NAME}` رفت.", quote=True)
        except Exception:
            pass

@app.on_message(filters.me & filters.command("clear", prefixes=["/", "."]))
async def clear_handler(client: Client, message):
    await message.edit_text(f"🧹 در حال بررسی پوشه `{FOLDER_NAME}`...")
    chat_ids = await get_folder_chat_ids(client)
    if not chat_ids:
        return await message.edit_text(f"📁 پوشه `{FOLDER_NAME}` کاملاً خالی است!")

    left_count, skipped_count, total = 0, 0, len(chat_ids)
    await message.edit_text(f"🚀 شروع خروج از **{total}** کانال...")

    for i, chat_id in enumerate(chat_ids, 1):
        if chat_id in whitelist_chats:
            skipped_count += 1
            continue
        try:
            await client.leave_chat(chat_id)
            left_count += 1
            await asyncio.sleep(2.5)
        except FloodWait as e:
            await asyncio.sleep(e.value + 1)
            try:
                await client.leave_chat(chat_id)
                left_count += 1
            except: pass
        except: pass

        if i % 5 == 0 or i == total:
            try:
                await message.edit_text(f"⏳ پیشرفت: {i}/{total}\n✅ خارج شده: {left_count}\n🛡️ لیست سفید: {skipped_count}")
            except: pass

    await remove_all_from_clear_folder(client)
    await message.edit_text(f"🎉 **پاکسازی تمام شد!**\n🧹 لفت داده شد: `{left_count}`\n🛡️ حفظ شده: `{skipped_count}`")

@app.on_message(filters.me & filters.command("list", prefixes=["/", "."]))
async def list_handler(client: Client, message):
    chat_ids = await get_folder_chat_ids(client)
    if not chat_ids: return await message.edit_text(f"📁 پوشه `{FOLDER_NAME}` خالی است.")
    text = f"📋 **لیست چت‌های پوشه `{FOLDER_NAME}` ({len(chat_ids)} عدد):**\n\n"
    for cid in chat_ids:
        is_wl = " 🛡️ (Whitelist)" if cid in whitelist_chats else ""
        try:
            c = await client.get_chat(cid)
            text += f"• **{c.title}** (`{cid}`){is_wl}\n"
        except:
            text += f"•
