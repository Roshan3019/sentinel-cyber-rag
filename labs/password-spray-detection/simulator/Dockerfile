FROM python:3.12-alpine
WORKDIR /lab
COPY simulate.py .
RUN addgroup -S lab && adduser -S -G lab lab && chown -R lab:lab /lab
USER lab
ENTRYPOINT ["python", "simulate.py"]
CMD ["--target", "http://auth-api:8080"]
