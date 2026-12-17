#!/usr/bin/env bash
# Google Cloud の「鍵なし認証（Workload Identity 連携）」を設定するスクリプト。
# Google Cloud の Cloud Shell に丸ごと貼り付けて実行する。
set -euo pipefail

PROJECT_ID="${PROJECT_ID:?GCPのプロジェクトIDを指定してください}"
REPO="${REPO:?オーナー名/リポジトリ名を指定してください}"
SA=threads-bot@${PROJECT_ID}.iam.gserviceaccount.com

PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
gcloud services enable iamcredentials.googleapis.com sts.googleapis.com --project="$PROJECT_ID"

gcloud iam workload-identity-pools describe github --project="$PROJECT_ID" --location=global >/dev/null 2>&1 || \
  gcloud iam workload-identity-pools create github --project="$PROJECT_ID" --location=global \
    --display-name="GitHub Actions"

gcloud iam workload-identity-pools providers describe github --project="$PROJECT_ID" --location=global \
  --workload-identity-pool=github >/dev/null 2>&1 || \
  gcloud iam workload-identity-pools providers create-oidc github --project="$PROJECT_ID" --location=global \
    --workload-identity-pool=github --display-name="GitHub" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
    --attribute-condition="assertion.repository=='${REPO}'"

gcloud iam service-accounts add-iam-policy-binding "$SA" --project="$PROJECT_ID" \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/attribute.repository/${REPO}" \
  --condition=None >/dev/null

echo
echo "===== 完了 ====="
echo "GCP_WIF_PROVIDER=projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/providers/github"
echo "GCP_SERVICE_ACCOUNT=${SA}"
