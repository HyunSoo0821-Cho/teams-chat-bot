import asyncio
import logging
from botbuilder.core import ActivityHandler, TurnContext
from botbuilder.schema import Activity, ActivityTypes, ChannelAccount, TextFormatTypes
from src.rag.chain import ask_chatbot, stream_chatbot

logger = logging.getLogger(__name__)

class MyBot(ActivityHandler):
    async def on_message_activity(self, turn_context: TurnContext):
        user_text = turn_context.activity.text

        if not user_text or not user_text.strip():
            await turn_context.send_activity("질문을 입력해주세요.")
            return

        user_id = turn_context.activity.from_property.id

        initial_response = await turn_context.send_activity("...")
        reply_id = initial_response.id

        accumulated = ""
        token_count = 0

        try:
            async for chunk in stream_chatbot(user_text, user_id):
                accumulated += chunk
                token_count += 1

                if token_count >= 15:
                    update = Activity(id=reply_id, type=ActivityTypes.message, text=accumulated)
                    await turn_context.update_activity(update)
                    token_count = 0

            if accumulated:
                update = Activity(id=reply_id, type=ActivityTypes.message, text=accumulated, text_format=TextFormatTypes.markdown)
                await turn_context.update_activity(update)

        except Exception as e:
            logger.error(f"stream_chatbot 오류: {e}", exc_info=True)
            await turn_context.send_activity("오류가 발생했습니다. 잠시 후 다시 시도해주세요.")

    async def on_members_added_activity(self, members_added: list[ChannelAccount], turn_context: TurnContext):
        for member in members_added:
            if member.id != turn_context.activity.recipient.id:
                await turn_context.send_activity(
                    "안녕하세요! 사내 규정 및 가이드라인 안내 챗봇입니다. 궁금한 사항을 자유롭게 질문해 주세요."
                )
