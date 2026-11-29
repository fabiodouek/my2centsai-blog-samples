# The Dockerfile from the AWS Emulator user guide (getting-started-docker),
# with the Arm package for Apple silicon. For x86_64, use aws-emulator-x86_64.rpm.
# LTS/latest changes several times a day. To pin the version the post tested, use
# .../aws-emulator/LTS/aws-emulator-1.0.821-1-aarch64.rpm instead.
FROM public.ecr.aws/amazonlinux/amazonlinux:2023-minimal
ADD https://downloads.aws.com/aws-emulator/packages/aws-emulator/LTS/latest/aws-emulator-aarch64.rpm /tmp/aws-emulator.rpm
RUN rpm -i /tmp/aws-emulator.rpm && rm /tmp/aws-emulator.rpm \
    && mkdir -p /home/emulator && chown 1000 /home/emulator
USER 1000
ENV HOME=/home/emulator EMULATOR_BIND_ADDRESS=0.0.0.0
ENTRYPOINT ["aws-emulator"]
