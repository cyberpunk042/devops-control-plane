# The dashboard, for the project mounted in /project:
#
#   docker build -t devops-control-plane .
#   docker run --rm -p 127.0.0.1:8000:8000 -v "$PWD:/project" devops-control-plane
#
# Any other command works too, for example: ... devops-control-plane status
#
# Keep 127.0.0.1 in -p: the dashboard has no login.
FROM python:3.12-slim

LABEL maintainer="cyberpunk042"
LABEL description="DevOps Control Plane — project automation engine"

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    # The mounted project belongs to another user, which git refuses by default
    && git config --system --add safe.directory /project

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY devops_control_plane/ devops_control_plane/
RUN pip install --no-cache-dir ".[web]"

WORKDIR /project
EXPOSE 8000

ENTRYPOINT ["controlplane"]
# --mock: actions are simulated. Leave it out to run them for real
CMD ["web", "--host", "0.0.0.0", "--port", "8000", "--mock"]
