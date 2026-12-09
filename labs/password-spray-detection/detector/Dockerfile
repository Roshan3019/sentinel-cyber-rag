FROM python:3.12-alpine
WORKDIR /lab
COPY detect.py .
RUN addgroup -S lab && adduser -S -G lab lab && chown -R lab:lab /lab
USER lab
ENTRYPOINT ["python", "detect.py"]
CMD ["/logs/auth.jsonl", "--threshold", "5", "--window", "60"]
