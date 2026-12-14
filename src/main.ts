import { createApp } from 'vue'
import App from './App.vue'
import { router } from './router'
import { prefetchRealBootstrap } from './api'
import './style.css'

// 与路由懒加载并行预取后端基础数据，缩短首屏呈现时间
if (!/^#\/(evals|benchmarks)(?:[/?]|$)/.test(location.hash)) prefetchRealBootstrap()

createApp(App).use(router).mount('#app')
