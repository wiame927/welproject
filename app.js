// URL du backend FastAPI
// app.js
// L'URL devient relative car le frontend et le backend sont servis par le même domaine (Render)
const BACKEND_URL = "/generate_schedule";
const form = document.getElementById('upload-form');
const schedulesContainer = document.getElementById('schedules-container');
const suggestionsList = document.getElementById('suggestions-list');

form.addEventListener('submit', async (e) => {
  e.preventDefault();

  const formData = new FormData(form);

  try {
    // Ici on utilise la variable BACKEND_URL au lieu de mettre l'URL en dur
    const response = await fetch(BACKEND_URL, {
      method: 'POST',
      body: formData
    });

    const data = await response.json();

    // Affichage des emplois du temps
    schedulesContainer.innerHTML = '';
    data.schedule.forEach((item, index) => {
      const div = document.createElement('div');
      div.innerHTML = `<h3>Emploi du temps ${index + 1}</h3>
      <table>
        <thead>
          <tr>
            <th>Matière</th>
            <th>Groupe</th>
            <th>Salle</th>
            <th>Créneau</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>${item.subject_id}</td>
            <td>${item.group_id}</td>
            <td>${item.room_id}</td>
            <td>${item.timeslot_id}</td>
          </tr>
        </tbody>
      </table>`;
      schedulesContainer.appendChild(div);
    });

    // Affichage suggestions IA
    suggestionsList.innerHTML = '';
    data.suggestions.forEach(s => {
      const li = document.createElement('li');
      li.textContent = s;
      suggestionsList.appendChild(li);
    });

  } catch (err) {
    alert("Erreur lors de la génération du planning : " + err);
  }
});
