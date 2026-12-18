#!/bin/bash

git add .
git commit -m "v. `./showversion.sh`"
git push
