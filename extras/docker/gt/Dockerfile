# Test image for the GT instance: the official wger/server image with this
# fork's Python code and settings on top.
#
# It only replaces source files, so it is valid while the fork is close to the
# upstream commit the base image was built from (same dependencies, same
# frontend assets). Build from the repository root:
#
#   docker build -f extras/docker/gt/Dockerfile \
#     --build-arg SOURCE_COMMIT=$(git rev-parse HEAD) \
#     --build-arg APT_REFRESH=$(date +%F) -t wger-gt:dev .
#
# For anything beyond the test instance, build extras/docker/production instead.
#
# The base is pinned by digest, so every build (and every rollback) starts from
# the same upstream image. To move to a newer one, read its digest with
#   docker buildx imagetools inspect wger/server:latest
# (or Docker Hub's tag page), put it here, and test it on the test server first.
# wger/server:latest of 2026-12-04, the base of the image in production since 2026-12-07.
ARG BASE_IMAGE=wger/server@sha256:2e6f9a0bcc81c852adbe1606c81aa37c4d364a5f672745cc19629a0fb17d1571
FROM ${BASE_IMAGE}

# Security fixes for the base image's Ubuntu packages (openssl, libc, python...):
# the upstream image is only rebuilt now and then, so apply pending updates here.
# Docker caches this layer while the base digest stays the same, so without a
# changing value the updates of the first build would be reused forever. Pass
# the day of the build to rerun it:  --build-arg APT_REFRESH=$(date +%F)
ARG APT_REFRESH=""
USER root
RUN echo "Ubuntu updates as of: ${APT_REFRESH:-cached layer}" \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get -y upgrade --no-install-recommends \
    && apt-get clean && rm -rf /var/lib/apt/lists/*
USER wger

COPY --chown=wger:wger wger /home/wger/src/wger
COPY --chown=wger:wger settings /home/wger/src/settings

# Dependencies the fork adds on top of the base image (keep in step with pyproject.toml),
# and security releases newer than the base image's (keep in step with uv.lock):
# Django 6.0.11 fixes seven CVEs of the 6.0.10 in the base image.
RUN python3 -m pip install --user --no-cache-dir --break-system-packages \
    "pywebpush==2.5.0" \
    "Django==6.0.11"

# The commit this image runs, so the app links to its exact source code (AGPL
# section 13). Build with --build-arg SOURCE_COMMIT=$(git rev-parse HEAD).
ARG SOURCE_COMMIT=""
ENV SOURCE_COMMIT=${SOURCE_COMMIT}
