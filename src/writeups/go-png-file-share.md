---
title: "Go로 PNG 파일 공유 서버 만들기"
date: "2026-11-24"
category: "개발"
tags: [Go, Web Backend, File Upload, Security]
difficulty: "Project"
readTime: "7 min read"
summary: "Go로 PNG 공유 서버를 만들고, 파일 검증부터 무료 외부 배포와 실제 업로드·다운로드 확인까지 진행한 과정"
---

Go를 공부하면서 파일 하나가 서버에 올라가고, 다시 공유 링크로 내려받아지는 과정을 직접 만들어 보고 싶었다. 브라우저에서만 되는 화면이 아니라 터미널의 `curl`로도 같은 기능을 사용할 수 있게 하는 것이 목표였다. 파일 업로드는 아무 내용이나 받아 저장하면 위험할 수 있어서, 이번에는 PNG만 허용하는 작은 서버로 범위를 정했다.

완성한 흐름은 간단하다. 사용자가 PNG를 보내면 서버가 형식을 확인해 저장하고, 추측하기 어려운 공유 링크를 돌려준다. 링크를 가진 사람은 원본 파일을 다운로드할 수 있다. 업로드에는 키가 필요하지만 다운로드에는 키가 필요하지 않다. 따라서 링크 자체도 함부로 공개하면 안 된다.

현재 서비스는 [Go PNG 파일 공유 서버](https://luxferre-go-file-share.vercel.app/)에서 열어볼 수 있다. 업로드 키는 공개하지 않았으므로 방문자는 화면과 서버 상태를 확인할 수 있고, [검증용 파란 PNG](https://luxferre-go-file-share.vercel.app/s/11b8cd617a7197f231babc5bcef55ac4ff70e9d4b424f5202b38771bbb606b78)를 내려받아 공유 링크 동작을 확인할 수 있다.

## 서버 연결부터 확인했다

처음에는 Ubuntu에서 Go 서버를 띄우고 브라우저와 `curl`로 `/health`를 열었다. 둘 다 `ok`가 나와서 서버가 요청을 받고 있다는 사실을 확인했다. 그다음 `curl`로 `sample.png`를 올리려 했지만 파일을 찾을 수 없다는 메시지가 나왔다. 서버 코드의 문제가 아니라 다운로드 폴더에 있는 실제 파일 이름이 `sample.png.png`였기 때문이다. 이름을 바로잡고 다시 보내자 서버가 `201 Created`를 응답했다.

이때 업로드와 다운로드를 별개로 확인해야 한다는 걸 알았다. 첫 버전은 저장된 파일명만 응답했기 때문에, 업로드가 성공해도 다른 사람이 사용할 공유 주소는 없었다. 그래서 공유 링크를 만들고 해당 링크로 파일을 내려받는 경로를 추가했다. 마지막으로 브라우저에서 파일을 고르는 화면을 붙였다.

2026년 11월 29일에는 로컬 Docker 컨테이너에서 같은 서버를 다시 실행해 PNG 업로드를 확인했다. 아래는 브라우저에 `업로드 완료`와 공유 링크가 표시된 실제 화면이다. 주소가 `localhost`인 만큼 이 화면은 로컬 동작의 기록이다.

![로컬 환경에서 PNG 업로드를 완료한 화면](/writeups/go-png-file-share-local-demo.png)

처음 실습할 때는 Cloudflare Quick Tunnel로 외부 접속도 확인했다. 하지만 터널을 종료하면 주소가 작동하지 않고, 다시 켜도 새 주소가 발급된다. 그래서 임시 주소를 글에서 빼고, 11월 29일에 Vercel의 고정 주소로 다시 배포했다. 업로드한 파일은 Cloudinary에 저장한다. [Cloudflare Quick Tunnel 안내](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

## 파일을 보내는 방법은 두 가지

웹 화면을 붙일 때 업로드 코드를 다시 만들 필요는 없었다. 브라우저의 `FormData`와 터미널의 `curl -F`가 둘 다 `file`이라는 이름으로 같은 API에 파일을 보낸다. 서버는 업로드 키와 파일을 확인한 뒤 파일을 저장하고, 응답 본문에 공유 링크 한 줄을 돌려준다. 다운로드는 그 링크를 여는 별도 요청이다.

| 주소 | 하는 일 |
| --- | --- |
| `GET /` | 파일 선택 화면 열기 |
| `POST /api/files` | PNG 저장 후 `201 Created`와 공유 링크 반환 |
| `GET /s/{token}` | 링크에 연결된 PNG를 첨부 파일로 다운로드 |

터미널에서도 같은 공개 주소에 파일을 보낼 수 있다. 아래는 Ubuntu나 WSL의 `bash`에서 실행하는 예시다. `sample.png`는 현재 폴더에 둔 PNG 파일이고, 업로드 키는 서버 운영자만 가진다.

```bash
BASE_URL=https://luxferre-go-file-share.vercel.app
read -rs -p '업로드 키: ' UPLOAD_KEY
echo
SHARE_URL=$(printf 'Authorization: Bearer %s\n' "$UPLOAD_KEY" | curl -fsS -H @- \
  -F 'file=@sample.png' "$BASE_URL/api/files")
unset UPLOAD_KEY
curl -fsS "$SHARE_URL" -o downloaded.png
cmp sample.png downloaded.png
```

## `.png`로 끝나는지만 보면 될까?

확장자는 파일 이름만 바꿔도 달라진다. 그래서 `.png` 확장자 확인만으로는 충분하지 않다. 서버는 먼저 업로드 키를 검사하고 요청 크기를 제한한다. 이후 확장자와 실제 바이트에서 판별한 MIME 타입을 비교하고, Go의 PNG 디코더로 이미지가 끝까지 읽히는지도 확인한다. 디코딩 전에 가로·세로와 총 픽셀 수도 확인한다. 로컬에서는 한 파일을 최대 5 MiB, 외부 배포에서는 4 MiB로 제한했다. Vercel 함수의 요청 본문 제한이 4.5 MB라서 파일 크기와 업로드 양식에 여유를 둔 값이다. 아래는 MIME 확인과 디코딩 부분만 발췌한 코드다. [OWASP 파일 업로드 가이드](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html), [Vercel 함수 제한](https://vercel.com/docs/functions/limitations)

```go
if http.DetectContentType(data) != "image/png" {
    http.Error(w, "파일 내용이 PNG 형식과 일치하지 않습니다.", http.StatusUnsupportedMediaType)
    return
}

// 가로·세로와 총 픽셀 수를 확인한 뒤 실행한다.
if _, err := png.Decode(bytes.NewReader(data)); err != nil {
    http.Error(w, "PNG 파일이 손상되었습니다.", http.StatusUnsupportedMediaType)
    return
}
```

## 서버를 다시 켜도 링크가 남게 하기

처음 버전에서는 링크의 토큰과 저장된 파일명을 메모리의 `map`으로 연결했다. 이 방식으로는 서버를 끄는 순간 연결 정보가 사라진다. 지금은 링크에 들어갈 난수 토큰을 만들고 그 SHA-256 값으로 파일명을 정한다. 다운로드 요청이 오면 같은 계산을 해서 파일을 찾을 수 있다.

```go
func storageName(token string) string {
    return fmt.Sprintf("%x.png", sha256.Sum256([]byte(token)))
}
```

이렇게 하면 사용자가 보낸 파일명이 저장 경로나 Cloudinary의 저장 이름에 들어가지 않는다. 다운로드 요청 때도 토큰으로 같은 이름을 계산해 파일을 찾는다. 로컬 실행에서는 파일을 웹 화면과 분리한 폴더에 넣고 `os.OpenRoot`로 그 폴더 안에서만 읽고 쓴다. 저장이 끝나기 전 다운로드되지 않도록 임시 이름을 사용한 뒤 최종 이름으로 바꾼다. [Go `os.Root` 문서](https://pkg.go.dev/os#Root)

외부 배포에서는 저장 위치를 바꿨다. Vercel 함수의 로컬 파일은 다음 실행까지 남는다고 보장할 수 없어, 서버가 검증한 PNG를 Cloudinary에 저장한다. Cloudinary API 키와 업로드 키는 Vercel의 Production 환경 변수에만 넣었다. 공유 링크는 내 서버 주소를 가리키고, 다운로드 요청이 오면 서버가 Cloudinary에서 파일을 읽어 전달한다. 로컬 디스크와 외부 저장소가 같은 `Put`·`Get` 인터페이스를 쓰게 해 업로드 처리 코드는 그대로 두었다. [Vercel 함수 파일 시스템 안내](https://vercel.com/docs/functions/limitations), [Cloudinary 이미지 업로드 API](https://cloudinary.com/documentation/image_upload_api_reference)

## 공개 서버에서 업로드와 원격 다운로드 확인

2026년 11월 30일, [실제 서비스](https://luxferre-go-file-share.vercel.app/)의 웹 화면에서 검증용 PNG를 올리고 새 공유 링크가 만들어지는 과정을 녹화했다. 이어서 GitHub Actions의 별도 Ubuntu 실행기에서 그 링크를 `curl`로 내려받아 원본 파일과 SHA-256을 비교했다. [검증 영상 보기](/writeups/go-png-file-share-production-proof.mp4)에는 웹 업로드와 원격 검증 작업의 성공 화면을 담았다. 업로드 키는 비밀번호 입력란에 가려져 있고 영상이나 글에 공개하지 않았다.

![공개 서버에서 PNG 업로드를 완료하고 공유 링크를 받은 화면](/writeups/go-png-file-share-production-proof.png)

원격 실행 로그에는 `downloaded.png: PNG image data, 64 x 64`와 `downloaded.png: OK`가 출력됐다. 여기서 `OK`는 다운로드한 파일의 SHA-256이 업로드한 파일의 값 `c2b31b62ee73f027c566d65ae60167bc937aedf07e47ddbc7d4093ecbc27117a`와 같다는 뜻이다. [원격 검증 실행 기록](https://github.com/jungmingi-lab/morningstarsec.dev/actions/runs/46351525254)과 [검증에 사용한 명령](https://github.com/jungmingi-lab/morningstarsec.dev/blob/main/.github/workflows/verify-go-file-share.yml)을 공개해 두었다. [이때 만든 공유 링크](https://luxferre-go-file-share.vercel.app/s/1d05f84c373140d41ac37102e6baafed704e77a15085a992007d0e00c02f1cf4)에서도 같은 PNG를 내려받을 수 있다.

## 직접 확인한 결과

| 확인한 동작 | 결과 |
| --- | --- |
| 실습 당시 임시 공개 주소에서 브라우저와 curl로 업로드·다운로드 | 당시 성공. 임시 주소는 현재 만료됨 |
| 2026년 11월 29일 로컬 Docker에서 PNG 업로드·다운로드 | `201 Created`·`200 OK`, 원본과 다운로드 파일의 SHA-256 일치 |
| 로컬 컨테이너 재시작 후 기존 링크로 다운로드 | `200 OK`, 원본과 다운로드 파일의 SHA-256 일치 |
| Vercel 공개 주소에서 `/health`와 웹 화면 열기 | 둘 다 `200 OK`; `/health`는 `ok` 반환 |
| Vercel 공개 주소에서 PNG 업로드·다운로드 | `201 Created`·`200 OK`, 원본과 다운로드 파일의 SHA-256 일치 |
| 2026년 11월 30일 웹 업로드 후 별도 Ubuntu 실행기에서 다운로드 | 원격 실행 성공, `downloaded.png: OK` |
| 업로드 키 없이 전송 | `401 Unauthorized` |
| `.txt` 확장자 또는 PNG가 아닌 내용 | `415 Unsupported Media Type` |
| 로컬에서 5 MiB 초과 | `413 Request Entity Too Large` |
| 존재하지 않는 공유 링크 | `404 Not Found` |
| 새 서버 인스턴스가 기존 저장 폴더 사용 | 기존 링크로 다운로드 성공 |

## 만들면서 배운 점

이번 실습에서는 요청이 어느 단계에서 실패했는지 나눠 보는 것이 가장 도움이 됐다. `/health`의 `ok`는 서버 연결만 확인해 주고, `curl`의 파일 경로 오류는 서버에 도착하기 전 문제였다. `201 Created`가 나온 뒤에도 공유 링크로 다운로드하고 원본과 같은지 확인해야 전체 흐름을 검증할 수 있었다.

공개 배포까지 해보니 서버가 켜졌다는 것과 파일이 실제로 공유된다는 것은 다른 확인 작업이었다. 이번에는 공개 주소에서 키 없이 업로드하면 `401`, 키를 넣어 올리면 `201`, 받은 링크로 내려받으면 `200`이 나오는 것까지 확인했다. 공유 링크는 토큰을 아는 사람이면 사용할 수 있고, 한 번 만든 링크를 취소하는 기능은 아직 없다. 다음에는 잘못 공유한 링크를 폐기하는 기능을 붙여보고 싶다.
