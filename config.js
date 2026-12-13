// Única coisa a mudar à mão: o número de WhatsApp da Joana, com indicativo e sem "+" nem espaços.
window.CONFIG = {
  whatsapp: "351962983391",
  nome: "Joana",
  namorado: "David",
  // Base de dados (Supabase). A "anon key" é pública de propósito: sem o código secreto não dá para ler nem gravar nada.
  supabaseUrl: "https://gbqgkjhwztrxclawnvil.supabase.co",
  supabaseKey: "sb_publishable_UiFiOkn_TZVq7CjHuINvFA_kvfBbF8E",
  // Chave do TMDB (pesquisa de filmes e cartazes). Vazia = só sugere os filmes da app.
  tmdbKey: "b40f08b861fa699a1e6168a4f7d9189a"
};
