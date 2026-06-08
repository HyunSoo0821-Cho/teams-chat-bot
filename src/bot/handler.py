import asyncio
import logging
from botbuilder.core import ActivityHandler, TurnContext
from botbuilder.schema import Activity, ActivityTypes, ChannelAccount, TextFormatTypes
from src.rag.chain import ask_chatbot, stream_chatbot

logger = logging.getLogger(__name__)

LOADING_FRAMES = [
    '💊 ░░░░░░░░', 
    '■■ 💊 ░░░░░', 
    '■■■■ 💊 ░░', 
    '■■■■■■ 💊 '
]

async def _animate_loading(turn_context: TurnContext, reply_id: str, stop_event: asyncio.Event):
    i = 0
    while not stop_event.is_set():
        update = Activity(id=reply_id, type=ActivityTypes.message, text=LOADING_FRAMES[i % len(LOADING_FRAMES)])
        await turn_context.update_activity(update)
        i += 1
        await asyncio.sleep(0.5)


class MyBot(ActivityHandler):
    async def on_message_activity(self, turn_context: TurnContext):
        user_text = turn_context.activity.text

        if not user_text or not user_text.strip():
            await turn_context.send_activity("질문을 입력해주세요.")
            return

        user_id = turn_context.activity.from_property.id

        await turn_context.send_activity(Activity(type=ActivityTypes.typing))
        initial_response = await turn_context.send_activity(LOADING_FRAMES[0])
        reply_id = initial_response.id

        stop_event = asyncio.Event()
        animation_task = asyncio.create_task(_animate_loading(turn_context, reply_id, stop_event))

        accumulated = ""
        token_count = 0

        try:
            async for chunk in stream_chatbot(user_text, user_id):
                if not stop_event.is_set():
                    stop_event.set()
                    animation_task.cancel()

                accumulated += chunk
                token_count += 1

                if token_count >= 5:
                    update = Activity(id=reply_id, type=ActivityTypes.message, text=accumulated)
                    await turn_context.update_activity(update)
                    token_count = 0

            if accumulated:
                update = Activity(id=reply_id, type=ActivityTypes.message, text=accumulated, text_format=TextFormatTypes.markdown)
                await turn_context.update_activity(update)

        except Exception as e:
            stop_event.set()
            animation_task.cancel()
            logger.error(f"stream_chatbot 오류: {e}", exc_info=True)
            await turn_context.send_activity("오류가 발생했습니다. 잠시 후 다시 시도해주세요.")

    async def on_members_added_activity(self, members_added: list[ChannelAccount], turn_context: TurnContext):
        for member in members_added:
            if member.id != turn_context.activity.recipient.id:
                await turn_context.send_activity(
                    "안녕하세요! 사내 규정 및 가이드라인 안내 챗봇입니다. 궁금한 사항을 자유롭게 질문해 주세요."
                )
