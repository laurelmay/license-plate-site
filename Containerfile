FROM docker.io/library/python:3.13-slim

RUN useradd -m licenseplate -u 1000 -d /app/licenseplate

WORKDIR /app/licenseplate

USER licenseplate

COPY --chown=1000:1000 . ./

RUN pip install --user --no-cache-dir -r requirements.txt

EXPOSE 8000

CMD ["./entrypoint.sh"]