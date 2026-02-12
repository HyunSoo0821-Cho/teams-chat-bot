from botbuilder.core import ActivityHandler, TurnContext
from botbuilder.schema import ChannelAccount
from rag_chatbot_v1 import get_rag_response  # 아까 만든 함수 Import

class MyBot(ActivityHandler):
    # 1. 메시지가 들어왔을 때 실행되는 함수
    async def on_message_activity(self, turn_context: TurnContext):
        user_text = turn_context.activity.text
        
        # RAG 엔진에 질문을 던지고 답을 받음
        response_text = get_rag_response(user_text)
        
        # Teams로 답변 발송
        await turn_context.send_activity(response_text)

    # 2. 봇이 대화방에 처음 추가되었을 때 실행되는 함수 (인사말)
    async def on_members_added_activity(self, members_added: ChannelAccount, turn_context: TurnContext):
        for member in members_added:
            if member.id != turn_context.activity.recipient.id:
                await turn_context.send_activity("안녕하세요! 사내 규정 안내 봇입니다. 무엇을 도와드릴까요?")