# EatLog 개인 배포

[서비스 열기](https://eatlog-jisoo.vercel.app/) · [팀 프로젝트](https://github.com/Oh-giseok/Eatlog)

React와 Vite로 만든 고객·매장 화면을 Vercel에서 제공하고, Railway의 FastAPI 서버가 Neon PostgreSQL에 연결됩니다. 개인 데모는 가상 매장 100곳으로 구성했습니다.

## 개인 배포에서 달라진 점

- Google 계정 선택과 카카오·네이버 재인증을 요청합니다. 공급자 인증이 성공하면 처음 방문한 사용자는 고객 계정으로 가입합니다. 매장 권한은 자동 부여하지 않습니다.
- 인증 요청에 PostgreSQL 연결 풀을 사용합니다. Vercel은 API 요청과 OAuth 콜백을 개인 서버로 전달합니다.
- [개인 배포 변경분](personal.patch)은 소스 5개와 의존성·배포 설정 3개를 포함합니다. 팀 개발 환경에서는 적용하지 않습니다.

## 재현 방법

이 커밋의 별도 사본에서만 아래 명령을 실행합니다. 패치는 ec2752f의 앱 소스를 기준으로 작성했습니다.

```powershell
git apply --check deploy/jisoo/personal.patch
git apply --whitespace=fix deploy/jisoo/personal.patch
uv sync --project apps/api --locked
Push-Location apps/web
npm ci
npm run build
Pop-Location
```

웹 루트는 apps/web입니다. 다른 프로젝트에서 재현할 때는 vercel.json의 두 rewrite 대상과 OAuth 공급자별 콜백 주소를 본인의 배포 주소로 교체하세요. [환경 설정 안내](../../docs/team/individual-deployment-spec.md)를 참고하세요.

API 이미지 빌드에는 별도 디렉터리에 apps/api의 src·pyproject.toml·uv.lock, scripts/migrate_auth.py, database/migrations를 원래 경로대로 복사하고 이 폴더의 Dockerfile을 루트에 둡니다. webp 폴더에 가상 매장 이미지와 index.json이 필요합니다. 인덱스는 menu 기준 상대 경로를 이미지 파일명에 연결합니다. 이미지가 없는 빈 환경에서는 빈 JSON 객체를 사용합니다. DB 마이그레이션은 별도 실행합니다.

인증 키, 개인 DB, 이미지 묶음 및 계정 데이터는 포함하지 않습니다. 배포는 수동으로 진행하며 브랜치 푸시만으로 서비스가 갱신되지는 않습니다.
