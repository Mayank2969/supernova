#!/bin/bash
# Local testing script for Supernova with MinIO

set -e

echo "🚀 Starting MinIO..."
docker compose up -d minio minio-setup

echo "⏳ Waiting for MinIO to be ready..."
sleep 5

echo "📦 Setting up environment..."
export SUPERNOVA_S3_BUCKET=supernova-logs
export SUPERNOVA_S3_REGION=us-east-1
export AWS_ACCESS_KEY_ID=minioadmin
export AWS_SECRET_ACCESS_KEY=minioadmin
export AWS_ENDPOINT_URL=http://localhost:9000

echo ""
echo "✅ MinIO is ready!"
echo ""
echo "📊 MinIO Console: http://localhost:9001"
echo "   Username: minioadmin"
echo "   Password: minioadmin"
echo ""
echo "🔧 Environment variables set:"
echo "   SUPERNOVA_S3_BUCKET=$SUPERNOVA_S3_BUCKET"
echo "   AWS_ENDPOINT_URL=$AWS_ENDPOINT_URL"
echo ""
echo "🏃 To run supernova:"
echo "   source .venv/bin/activate"
echo "   supernova start --foreground"
echo ""
echo "📁 To view logs in MinIO:"
echo "   Open http://localhost:9001 → Browse bucket 'supernova-logs'"
