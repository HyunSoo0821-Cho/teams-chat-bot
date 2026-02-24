
# EST 규정 봇 Teams 앱

## 📦 설치 전 필수 사항

**Teams에 업로드하기 전에 다음 3개 파일을 압축하여 `.zip` 파일로 생성해야 합니다:**
- `color.png`
- `outline.png`
- `manifest.json`

생성된 `.zip` 파일을 Teams 앱 스토어에 업로드할 수 있습니다.

---

## 📋 매니페스트 구성 요소

### 기본 정보
- **앱 이름**: EST 규정 봇
- **설명**: 사내 규정, 복지, 시설 이용 방법 안내 챗봇
- **개발사**: EST_LAB

### 🤖 봇 설정
- **Bot ID**: Azure Bot Service ID (필수)
- **범위**: 개인 채팅 (personal)
- **알림**: 일반 봇 (알림 전용 아님)
- **명령어**: `/도움말` - 사용 가능한 명령어 안내. manifest.json에서 추가 가능.

### 🎨 아이콘
- `color.png`: 컬러 아이콘
- `outline.png`: 아웃라인 아이콘
- **강조 색상**: #6264A7 (진한 보라)

### 🔐 권한
- `identity`: 사용자 신원 확인
- `messageTeamMembers`: 팀 멤버에게 메시지 전송

---

## 📝 파일 구조

```
project/
├── manifest.json
├── color.png
├── outline.png
└── README.md
```
