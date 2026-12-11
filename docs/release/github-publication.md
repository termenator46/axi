# GitHub publication guide

The archive contains a normal repository, including local history on main. Extract it and open a terminal in the axi directory. Git does not require reinitialization.

```sh
git status --short --branch
git log --oneline -3
git fsck --full
git remote -v
```

Run the Docker smoke on a host with Docker Engine. To include the browser, install Node 24, run npm ci and npx playwright install chromium in apps/web, then set AXI_CONTAINER_BROWSER=1 before launching the smoke script. For a source preview ahead of container acceptance, keep the caveat in README and label the release a candidate.

```sh
bash scripts/docker-smoke.sh
```

Create an empty repository named **axi** on your GitHub account. Leave README, license and initial commit unchecked. Copy its HTTPS or SSH clone URL. Then run the following commands inside the extracted axi folder, replacing the illustrative URL with your own repository URL:

```sh
git remote add origin https://github.com/YOUR-ACCOUNT/axi.git
git push -u origin main
```

Set the About description and topics from [portfolio.md](portfolio.md). Verify both screenshots render on the repository page. Review the first **Release checks** workflow. After the acceptance checks pass, create the chosen release tag and copy the matching CHANGELOG entry into GitHub Releases. Enable private vulnerability reporting in repository settings. Link to the public repository from your portfolio after it is visible.

If Git is unavailable on Windows, GitHub Desktop can add the extracted axi folder through **File → Add local repository** and **Publish repository**. Verify the account, visibility and repository name before publishing. Uploading only the ZIP to the GitHub web page would hide the normal source tree.
