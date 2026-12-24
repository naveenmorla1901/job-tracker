#!/bin/bash
# Script to generate an OpenSSH format key for GitHub Actions

# Generate a fresh ED25519 key OUTSIDE the repository, so it is never committed.
KEY="${HOME}/.ssh/job_tracker_deploy_key"
mkdir -p "${HOME}/.ssh"
ssh-keygen -t ed25519 -f "$KEY" -N "" -C "github-actions-deploy"

echo ""
echo "========== PUBLIC KEY - ADD TO SERVER =========="
echo "Run this command on your server:"
echo ""
echo "echo '$(cat ${KEY}.pub)' >> ~/.ssh/authorized_keys"
echo ""
echo "========== PRIVATE KEY - ADD TO GITHUB =========="
echo "Copy everything below this line and add it as the DEPLOYMENT_PRIVATE_KEY secret in GitHub:"
echo ""
cat "$KEY"
echo ""
echo "========== VERIFICATION =========="
echo ""
echo "Key type: $(ssh-keygen -l -f "$KEY")"
