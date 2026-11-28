import io
import aiohttp
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, BufferedInputFile

from services.nct_api import search_music
from keyboards.nct import songs_keyboard, quality_keyboard


router = Router()

songs_cache = {}
selected_songs = {}
#original_messages = {}

MAX_LOSSLESS_SIZE = 49 * 1024 * 1024

async def lossless_file(session: aiohttp.ClientSession, url: str, name: str):
	async with session.get(url, headers=NCT_DOWNLOAD_HEADERS, timeout=120) as response:
		response.raise_for_status()
		if response.content_length and response.content_length > MAX_LOSSLESS_SIZE:
			raise ValueError("file_too_large")

		buffer = io.BytesIO(await response.read())

	filename = f"{name or 'nhaccuatui'}.flac"
	return BufferedInputFile(buffer.getvalue(), filename=filename)

@router.message(Command("nct"))
async def nct_search(message: Message, http: aiohttp.ClientSession):

    keyword = message.text.replace("/nct", "").strip()

    if not keyword:
        await message.answer(
            "🚫 Vui lòng nhập tên bài hát muốn tìm kiếm.\n"
            "Ví dụ: /nct Tên bài hát",
            reply_to_message_id=message.message_id
        )
        return

    data = await search_music(http, keyword, 10)
    if not data:
        await message.answer("🚫 Không thể kết nối tới NhacCuaTui, thử lại sau.")
        return

    songs = data["data"]["songs"]

    songs_cache[message.from_user.id] = songs

    text = "🎵 Kết quả tìm kiếm:\n\n"

    for i, song in enumerate(songs, start=1):
        text += (
            f"{i}. {song['name']}\n"
            f"👤 {song['artistName']}\n\n"
        )

    await message.answer(
        text,
        reply_markup=songs_keyboard(songs),
        reply_to_message_id=message.message_id
    )


@router.callback_query(F.data.startswith("nct_song_"))
async def choose_song(callback: CallbackQuery):

    index = int(callback.data.split("_")[-1])

    songs = songs_cache.get(callback.from_user.id)

    if not songs:
        await callback.answer(
            "❌ Kết quả tìm kiếm đã hết hạn!",
            show_alert=True
        )
        return

    song = songs[index - 1]
    #print(song["streamURL"]) ####
    # Lưu bài hát mà user đã chọn
    selected_songs[callback.from_user.id] = song

    await callback.answer()

    keyboard = quality_keyboard(song)
    if keyboard is None:
        await callback.message.answer("❌ Bài này không có link tải.")
        return

    await callback.message.edit_text(
        f"🎵 {song['name']}\n\n"
        f"👤 {song['artistName']}\n\n"
        "Chọn chất lượng:",
        reply_markup=keyboard
    )


@router.callback_query(F.data.startswith("quality_"))
async def quality_choose(callback: CallbackQuery, http: aiohttp.ClientSession):

    # quality_128
    # quality_320
    # quality_lossless

    quality = callback.data.split("_", 1)[1]

    # Lấy bài hát đã chọn
    song = selected_songs.get(callback.from_user.id)

    if not song:
        await callback.answer(
            "❌ Không tìm thấy bài hát!",
            show_alert=True
        )
        return

    # Tìm URL tương ứng với chất lượng
    stream_url = None
    for stream in song.get("streamURL", []):
        if stream.get("type") == quality:
            stream_url = stream.get("download")
            break

    if not stream_url:
        await callback.answer(
            "❌ Không tìm thấy link tải!",
            show_alert=True
        )
        return
        
    
    await callback.answer("⏳ Đang gửi nhạc...")

    loading_text = (
		f"🎵 {song['name']}\n"
		f"👤 {song['artistName']}\n\n"
		f"⏳ Đang chuẩn bị bản {quality.upper()}..."
	)
    await callback.message.edit_text(loading_text)
    
    # await callback.message.answer_document(
    #     document=stream_url,
    #     #title=song["name"],
    #     #performer=song["artistName"]
    # )
    # await callback.message.delete()

    try:
		if quality == "lossless":
			document = await lossless_file(http, stream_url, song.get("name", ""))
		else:
			document = stream_url

		await callback.message.answer_document(
			document=document,
			caption=f"🎵 {song['name']}\n👤 {song['artistName']}",
		)
	except ValueError as error:
		if str(error) == "file_too_large":
			await callback.message.edit_text(
				"❌ File lossless lớn hơn 50 MB. Hãy chọn 320K nhé.",
				reply_markup=quality_keyboard(song),
			)
		else:
			await callback.message.edit_text("❌ File lossless không hợp lệ.", reply_markup=quality_keyboard(song))
	except (aiohttp.ClientError, asyncio.TimeoutError):
		await callback.message.edit_text(
			"❌ Không thể tải từ NhacCuaTui. Thử lại sau nhé.",
			reply_markup=quality_keyboard(song),
		)
	except Exception:
		await callback.message.edit_text(
			"❌ Không thể gửi bài hát. Vui lòng thử lại sau.",
			reply_markup=quality_keyboard(song),
		)
	else:
		await callback.message.delete()


