from botbuilder.core import ActivityHandler, TurnContext
from botbuilder.schema import ChannelAccount
from rag_chatbot import ask_chatbot

class MyBot(ActivityHandler):
    # 1. 메시지가 들어왔을 때 실행되는 함수
    async def on_message_activity(self, turn_context: TurnContext):
        user_text = turn_context.activity.text
        
        # 사용자에게 타이핑 중임을 알림 (선택적 UX 개선)
        await turn_context.send_activity("문서를 검색하고 답변을 작성 중입니다...")

        # RAG 엔진에 질문을 던지고 답을 받음
        response_text = ask_chatbot(user_text)
        
        # Teams로 답변 발송
        await turn_context.send_activity(response_text)

    # 2. 봇이 대화방에 처음 추가되었을 때 실행되는 함수 (인사말)
    async def on_members_added_activity(self, members_added: list[ChannelAccount], turn_context: TurnContext):
        for member in members_added:
            if member.id != turn_context.activity.recipient.id:
                await turn_context.send_activity(
                    "안녕하세요! 사내 규정 및 가이드라인 안내 챗봇입니다. 궁금한 사항을 자유롭게 질문해 주세요."
                )