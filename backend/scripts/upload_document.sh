#!/bin/bash
# 上传文档到知识库的示例脚本

TOKEN="<your-token>"
KB_ID="<knowledge-base-id>"
FILE_PATH="D:/4-MyProject/EasyRag/data/西游记简介.txt"

# 上传文档
curl -X POST "http://localhost:8000/api/v2/documents/upload" \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@$FILE_PATH" \
  -F "kb_id=$KB_ID" \
  -F "name=西游记简介"

echo "文档上传完成"

# 触发解析
curl -X POST "http://localhost:8000/api/v2/parse-tasks" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d "{\"doc_id\":\"<document-id>\"}"

echo "解析任务已创建"