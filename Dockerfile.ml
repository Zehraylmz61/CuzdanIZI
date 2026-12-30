FROM fintrack-ai:local
ENV MPLCONFIGDIR=/tmp/matplotlib
USER root
COPY requirements-ml.txt .
RUN pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu && pip install -r requirements-ml.txt
RUN mkdir -p /home/fintrack/.cache/huggingface && chown -R fintrack:fintrack /home/fintrack/.cache
COPY --chown=fintrack:fintrack . .
USER fintrack
CMD ["python", "-m", "scripts.finetune", "--epochs", "3"]
