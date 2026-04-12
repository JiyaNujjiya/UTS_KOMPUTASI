import os

import boto3
from botocore.exceptions import BotoCoreError, ClientError


def upload_to_s3(file_obj, filename: str) -> str:
    """Upload file object to AWS S3 and return its public URL."""
    aws_access_key_id = os.getenv("AWS_ACCESS_KEY_ID")
    aws_secret_access_key = os.getenv("AWS_SECRET_ACCESS_KEY")
    aws_region = os.getenv("AWS_REGION")
    bucket_name = os.getenv("S3_BUCKET_NAME")

    if not all([aws_access_key_id, aws_secret_access_key, aws_region, bucket_name]):
        raise ValueError("Konfigurasi AWS belum lengkap di environment variables.")

    s3_client = boto3.client(
        "s3",
        region_name=aws_region,
        aws_access_key_id=aws_access_key_id,
        aws_secret_access_key=aws_secret_access_key,
    )

    try:
        file_obj.seek(0)
        s3_client.upload_fileobj(
            file_obj,
            bucket_name,
            filename,
            ExtraArgs={
                "ContentType": file_obj.content_type or "application/octet-stream",
                "ACL": "public-read",
            },
        )
    except (ClientError, BotoCoreError) as exc:
        raise RuntimeError(f"Gagal upload ke S3: {exc}") from exc

    return f"https://{bucket_name}.s3.{aws_region}.amazonaws.com/{filename}"
