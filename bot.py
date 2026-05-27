import asyncio
import logging
from botbuilder.core import ActivityHandler, TurnContext
from botbuilder.schema import Activity, ActivityTypes, ChannelAccount
from rag_chatbot import ask_chatbot, stream_chatbot  # 스트리밍 함수 추가 26.5.27

logger = logging.getLogger(__name__)

class MyBot(ActivityHandler):
    async def on_message_activity(self, turn_context: TurnContext):
        user_text = turn_context.activity.text

        # 텍스트 없는 메시지(파일, 이미지 등) 수신 시 예외 방지 26.5.21
        if not user_text or not user_text.strip():
            await turn_context.send_activity("질문을 입력해주세요.")
            return

        user_id = turn_context.activity.from_property.id  # 사용자별 대화 히스토리 구분을 위한 ID 추출 26.5.27

        # 초기 메시지 전송 후 activity_id 저장 - 스트리밍 업데이트 기준점 26.5.27
        initial_response = await turn_context.send_activity("...")
        reply_id = initial_response.id

        accumulated = ""
        token_count = 0

        try:
            async for chunk in stream_chatbot(user_text, user_id):  # 토큰 단위 스트리밍 26.5.27
                accumulated += chunk
                token_count += 1

                if token_count >= 15:  # 15토큰마다 업데이트로 Teams API rate limit 방지 26.5.27
                    update = Activity(id=reply_id, type=ActivityTypes.message, text=accumulated)
                    await turn_context.update_activity(update)
                    token_count = 0

            # 스트리밍 완료 후 최종 메시지 업데이트 26.5.27
            if accumulated:
                update = Activity(id=reply_id, type=ActivityTypes.message, text=accumulated)
                await turn_context.update_activity(update)

        except Exception as e:
            logger.error(f"stream_chatbot 오류: {e}", exc_info=True)
            await turn_context.send_activity("오류가 발생했습니다. 잠시 후 다시 시도해주세요.")

    # 2. 봇이 대화방에 처음 추가되었을 때 실행되는 함수 (인사말)
    async def on_members_added_activity(self, members_added: list[ChannelAccount], turn_context: TurnContext):
        for member in members_added:
            if member.id != turn_context.activity.recipient.id:
                await turn_context.send_activity(
                    "안녕하세요! 사내 규정 및 가이드라인 안내 챗봇입니다. 궁금한 사항을 자유롭게 질문해 주세요."
                )