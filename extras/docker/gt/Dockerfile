# Test image for the GT instance: the official wger/server image with this
# fork's Python code and settings on top.
#
# It only replaces source files, so it is valid while the fork is close to the
# upstream commit the base image was built from (same dependencies, same
# frontend assets). Build from the repository root:
#
#   docker build -f extras/docker/gt/Dockerfile -t wger-gt:dev .
#
# For anything beyond the test instance, build extras/docker/production instead.
ARG BASE_IMAGE=wger/server:latest
FROM ${BASE_IMAGE}

COPY --chown=wger:wger wger /home/wger/src/wger
COPY --chown=wger:wger settings /home/wger/src/settings

# Dependencies the fork adds on top of the base image (keep in step with pyproject.toml)
RUN python3 -m pip install --user --no-cache-dir --break-system-packages "pywebpush==2.5.0"
