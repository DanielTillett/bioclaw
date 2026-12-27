# Apple Container image

Keep the scientific packages, bundled servers, build stages and shared entrypoint. Install the mount and util-linux packages for the guest mount and privilege drop. Remove the final USER directive so main groups can mask the project environment file. The host supplies a non-root user for other groups.
