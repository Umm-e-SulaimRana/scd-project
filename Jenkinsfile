pipeline {
  agent any
  options { timestamps(); disableConcurrentBuilds() }
  triggers { cron('H 2 * * *') }
  stages {
    stage('Checkout') {
      steps {
        checkout scm
        script { env.IMAGE_TAG = sh(script: 'git rev-parse HEAD', returnStdout: true).trim() }
      }
    }
    stage('Test') {
      steps {
        sh 'python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt'
        sh '.venv/bin/python -m unittest discover -s tests -v'
        sh '.venv/bin/python -m eval.run_retrieval'
      }
    }
    stage('Build') {
      steps { sh './scripts/build-images.sh "$IMAGE_TAG"' }
    }
    stage('Deploy and smoke test') {
      steps { sh './scripts/deploy-kind.sh "$IMAGE_TAG"' }
    }
  }
}
