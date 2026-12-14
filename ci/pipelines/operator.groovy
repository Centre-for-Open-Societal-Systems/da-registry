// Operator pipeline: releases that change prod and need a person to choose. It runs only on main, where it deploys
// prod (ci/pipelines/prod.groovy): prod-dry-run, then prod-deploy. Merges never reach this file: the Jenkinsfile's
// job runs ci/pipelines/dev.groovy and ci/pipelines/staging.groovy on their own.
// Job setup (done once by ASMIT, who is the only person who runs this job): a multibranch job whose Script Path is
// "Jenkinsfile.operator", with automatic branch and webhook triggering suppressed. Every build asks for approval by
// 'admin' before anything runs.
def call() {
    properties([parameters([
        choice(name: 'OPERATOR_ACTION', choices: ['prod-dry-run', 'prod-deploy'],
            description: 'main only. prod-dry-run: server dry run of the pinned chart on ATI prod, changes nothing. prod-deploy: upgrades the prod release to the chart in ci/deploy/oan-chart-prod.json; needs PROD_BACKUP_REF.'),
        string(name: 'PROD_BACKUP_REF', defaultValue: '',
            description: 'prod-deploy only: the reference of the DA database backup taken for this deploy (docs/prod-rollback.md). prod-deploy stops without it.')
    ])])
    if (env.CHANGE_ID || env.BRANCH_NAME != 'main') {
        error('The operator pipeline runs only on main, never for a pull request')
    }
    if (!params.OPERATOR_ACTION) {
        currentBuild.result = 'NOT_BUILT'
        echo 'Parameters are registered now. Start the build again with Build with Parameters.'
        return
    }
    if (!currentBuild.getBuildCauses('hudson.model.Cause$UserIdCause')) {
        currentBuild.result = 'NOT_BUILT'
        echo 'Operator actions run only when a person starts them, never from branch indexing or a webhook.'
        return
    }
    def allowed = env.BRANCH_NAME == 'main' ? ['prod-dry-run', 'prod-deploy'] : []
    if (!(params.OPERATOR_ACTION in allowed)) {
        error("${params.OPERATOR_ACTION} is not an action for ${env.BRANCH_NAME}; choose one of ${allowed}")
    }
    if (params.OPERATOR_ACTION == 'prod-deploy' && !params.PROD_BACKUP_REF?.trim()) {
        error('prod-deploy needs PROD_BACKUP_REF: take the DA database backup first (docs/prod-rollback.md)')
    }
    // Only ASMIT runs this job: the approval is restricted to the Jenkins 'admin' user.
    input message: "Run '${params.OPERATOR_ACTION}' on ${env.BRANCH_NAME} (PROD_BACKUP_REF=${params.PROD_BACKUP_REF ?: '-'})? prod-deploy upgrades ATI prod.", ok: 'Run', submitter: 'admin'
    env.PROD_DRY_RUN = params.OPERATOR_ACTION == 'prod-dry-run' ? '1' : '0'
    env.PROD_BACKUP_REF = params.PROD_BACKUP_REF?.trim() ?: ''
    def delivery
    node {
        checkout scm
        delivery = load('ci/pipelines/prod.groovy')
    }
    currentBuild.description = "Operator action: ${params.OPERATOR_ACTION}"
    delivery.call()
}
return this
