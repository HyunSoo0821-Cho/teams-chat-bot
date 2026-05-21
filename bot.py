import asyncio
import logging
from botbuilder.core import ActivityHandler, TurnContext
from botbuilder.schema import ChannelAccount
from rag_chatbot import ask_chatbot

logger = logging.getLogger(__name__)

class MyBot(ActivityHandler):
    async def on_message_activity(self, turn_context: TurnContext):
        user_text = turn_context.activity.text

        # 텍스트 없는 메시지(파일, 이미지 등) 수신 시 예외 방지 26.5.21
        if not user_text or not user_text.strip():
            await turn_context.send_activity("질문을 입력해주세요.")
            return

        await turn_context.send_activity("문서를 검색하고 답변을 작성 중입니다...")

        try:
            # ask_chatbot은 동기 함수라 직접 호출 시 이벤트 루프 블로킹 발생 26.5.21
            # to_thread로 별도 스레드에서 실행, wait_for로 30초 타임아웃 설정
            response_text = await asyncio.wait_for(
                asyncio.to_thread(ask_chatbot, user_text),
                timeout=30.0
            )
        except asyncio.TimeoutError:
            logger.error("ask_chatbot 타임아웃")
            response_text = "답변 생성에 시간이 초과되었습니다. 잠시 후 다시 시도해주세요."
        except Exception as e:
            logger.error(f"ask_chatbot 오류: {e}", exc_info=True)
            response_text = "오류가 발생했습니다. 잠시 후 다시 시도해주세요."

        await turn_context.send_activity(response_text)

    # 2. 봇이 대화방에 처음 추가되었을 때 실행되는 함수 (인사말)
    async def on_members_added_activity(self, members_added: list[ChannelAccount], turn_context: TurnContext):
        for member in members_added:
            if member.id != turn_context.activity.recipient.id:
                await turn_context.send_activity(
                    "안녕하세요! 사내 규정 및 가이드라인 안내 챗봇입니다. 궁금한 사항을 자유롭게 질문해 주세요."
                )