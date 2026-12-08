pipeline {
  agent any
  options { timestamps(); disableConcurrentBuilds(); skipDefaultCheckout() }
  triggers { pollSCM('H/2 * * * *'); cron('H 2 * * *') }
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
    stage('Nightly retrieval evaluation') {
      when { triggeredBy 'TimerTrigger' }
      steps {
        sh '.venv/bin/python -m eval.live_retrieval eval/live_queries.jsonl --snapshot data/live-cards.jsonl --min-mrr 0.975 > live-retrieval.json'
      }
      post { always { archiveArtifacts artifacts: 'live-retrieval.json', allowEmptyArchive: true } }
    }
    stage('Build') {
      steps { sh './scripts/build-images.sh "$IMAGE_TAG"' }
    }
    stage('Deploy and smoke test') {
      steps { sh './scripts/deploy-kind.sh "$IMAGE_TAG"' }
    }
  }
}
